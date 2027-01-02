import json
import logging
import sqlite3
import threading
import time
from datetime import UTC, datetime
from uuid import uuid4

from pm_robot import CFG, IDENT, MODE, now
from pm_robot.domain.assessment import Engine
from pm_robot.domain.contracts import command, command_digest

from .ports import Repository


class TelemetryDuringStop(ValueError):
    """A sample arrived after the API accepted a stop request."""


class Service:
    def __init__(self, db: Repository):
        self.db = db
        self.engine = Engine()
        self.acks = self.duplicates = self.retries = self.timeouts = 0
        self.stopping = False
        self.latency = None
        self.state = "offline"
        self.last = 0
        self.serial = "unknown"
        self.pi = False
        self.lock = threading.RLock()
        self.shutdown = threading.Event()
        self.active = None
        for row in db.rows("inspections", limit=1):
            if row["status"] == "running":
                i = row["inspection_id"]
                db.finish(
                    i,
                    "interrupted",
                    dict(
                        IDENT,
                        inspection_id=i,
                        scenario="normal",
                        action="stop",
                        event_time_utc=now(),
                        reason="interrupted",
                    ),
                )

    def health(self):
        online = (
            self.bus.client.is_connected()
            and time.monotonic() - self.last < 4
            and self.state != "offline"
        )
        return dict(
            mode=MODE,
            delivery=dict(
                publications=getattr(self.bus, "attempts", 0),
                broker_acks=getattr(self.bus, "broker_acks", 0),
                application_acks=self.acks,
                duplicates=self.duplicates,
                retries=self.retries,
                timeouts=self.timeouts,
                latency_ms=self.latency,
                storage_errors=getattr(self.bus, "storage_errors", 0),
            ),
            pi=("connected" if online else "offline") if self.pi else "unreported",
            serial=self.serial if online else "unknown",
            motor="unassigned" if MODE == "hardware" else "simulated",
            delivered=getattr(self.bus, "delivered", 0),
            errors=getattr(self.bus, "errors", 0),
            reconnects=max(0, getattr(self.bus, "connections", 1) - 1),
            broker=self.bus.client.is_connected(),
            robot=self.state
            if self.bus.client.is_connected() and time.monotonic() - self.last < 4
            else "offline",
            active=self.active,
        )

    def request(
        self,
        scenario,
        action="inspection",
        reason="stopped",
        *,
        request_id=None,
        lease=None,
    ):
        with self.lock:
            i = self.active if action == "stop" else (request_id or uuid4().hex)
            if not i:
                return {"error": "idle"}, 409
            cmd = dict(
                IDENT,
                inspection_id=i,
                event_time_utc=now(),
                scenario=scenario,
                action=action,
            )
            if action == "stop":
                cmd["reason"] = reason
            if not command.is_valid(cmd) or (
                MODE == "hardware" and scenario != "normal"
            ):
                return {"error": "invalid scenario"}, 400
            if action == "inspection":
                if self.active or self.health()["robot"] != "idle":
                    return {"error": "robot unavailable"}, 409
                try:
                    self.db.start(i, scenario, lease, cmd)
                except sqlite3.IntegrityError:
                    return {"error": "inspection conflict"}, 409
                self.stopping = False
                self.active = i
                self.deadline = time.monotonic() + 15
            elif reason == "stopped":
                if not self.stopping:
                    self.db.queue_stop(cmd)
                    self.stopping = True
                    self.deadline = time.monotonic() + 5
            else:
                self.db.finish(i, reason, cmd)
                self.active = None
            self.dispatch()
            return {"inspection_id": i}, 202

    def finish(self, status):
        self.db.finish(self.active, status)
        self.active = None

    def receive(self, topic, d):
        with self.lock:
            if topic == "state":
                if d.get("status") != "offline":
                    age = (
                        datetime.now(UTC) - datetime.fromisoformat(d["time"])
                    ).total_seconds()
                    if not -2 <= age < 4:
                        raise ValueError("stale state")
                if d.get("mode") == MODE and d.get("status") in (
                    "idle",
                    "moving",
                    "sampling",
                    "offline",
                    "blocked",
                    "emergency_stopped",
                ):
                    self.state = d["status"]
                    if MODE == "hardware":
                        self.pi = d.get("pi", self.pi) is True
                        self.serial = (
                            d.get("serial", "unknown")
                            if d.get("serial") in ("recent", "stale", "unconfirmed")
                            else "unknown"
                        )
                    self.last = time.monotonic() - (
                        age if self.state != "offline" else 0
                    )
                else:
                    raise ValueError("bad state")
            elif topic == "results/inspection" and "result_id" in d:
                self.terminal(d)
            elif topic == "results/inspection" and "phase" in d:
                i = d["inspection_id"]
                age = (
                    datetime.now(UTC) - datetime.fromisoformat(d["time"])
                ).total_seconds()
                if (
                    not -2 <= age <= 5
                    or d["action"] not in ("inspection", "stop")
                    or d["phase"]
                    not in ("received", "started", "rejected", "duplicate", "completed")
                ):
                    raise ValueError("bad acknowledgement")
                self.acknowledge(i, d)
            elif topic == "telemetry":
                if self.stopping:
                    raise TelemetryDuringStop("stopping")
                a = self.db.save(d, self.engine)
                self.deadline = time.monotonic() + 4
                return a
            elif (
                topic == "results/inspection"
                and self.active
                and d.get("inspection_id") == self.active
                and d.get("status")
                in (
                    "completed",
                    "blocked",
                    "failed",
                    "stopped",
                    "timeout",
                    "disconnected",
                    "interrupted",
                )
            ):
                self.finish_result(d["status"])
            else:
                raise ValueError("unexpected result")

    def terminal(self, d):
        i, action = d["inspection_id"], d["action"]
        if (
            not isinstance(i, str)
            or action not in ("inspection", "stop")
            or self.age(d["time"]) < -2
        ):
            raise ValueError("invalid terminal identity or time")
        row = next((r for r in self.db.commands(i) if r["action"] == action), None)
        if not row or command_digest(json.loads(row["payload"])) != d["digest"]:
            raise ValueError("unmatched result")
        outcome = d.get("status", d.get("phase"))
        if (
            ("phase" in d) == ("status" in d)
            or not isinstance(d["result_id"], str)
            or len(d["result_id"]) != 32
        ):
            raise ValueError("invalid terminal envelope")
        if "phase" in d:
            if outcome != "rejected" and (action != "stop" or outcome != "completed"):
                raise ValueError("invalid terminal phase")
        elif action != "inspection" or outcome not in (
            "completed",
            "blocked",
            "failed",
            "stopped",
            "timeout",
            "disconnected",
            "interrupted",
        ):
            raise ValueError("invalid outcome")
        # Store the original evidence even if the API watchdog already closed this run.
        self.db.store_result(d)
        if not row["terminal"]:
            if "phase" in d:
                self.acknowledge(i, d)
            elif self.active == i:
                self.finish_result(outcome)
            else:
                raise ValueError("inactive command")
        self.bus.send(
            "commands/confirm",
            dict(
                inspection_id=i,
                action=action,
                result_id=d["result_id"],
                digest=d["digest"],
                outcome=outcome,
            ),
        )

    def finish_result(self, status):
        if (
            status == "completed"
            and len(self.db.rows("telemetry", self.active, CFG["samples"]))
            != CFG["samples"]
        ):
            status = "incomplete"
        self.finish(status)

    def acknowledge(self, i, d):
        action = d["action"]
        row = next((r for r in self.db.commands(i) if r["action"] == action), None)
        if not row:
            raise ValueError("unknown command")
        phase = d["phase"]
        if "digest" in d and d["digest"] != command_digest(json.loads(row["payload"])):
            raise ValueError("unmatched receipt")
        if row["terminal"] or (row["started"] and phase == "rejected"):
            self.duplicates += 1
            return
        stamp = now()
        fields = {}
        if phase == "duplicate" or row.get(phase):
            self.duplicates += 1
            return
        if phase in ("received", "started"):
            fields[phase] = stamp
            if phase == "received":
                self.latency = round(1000 * self.age(row["persisted"]), 2)
        elif phase == "rejected" or (phase == "completed" and action == "stop"):
            fields.update(
                terminal=phase, finished=stamp, reason=str(d.get("reason") or "")[:100]
            )
            if action == "inspection" and self.active == i:
                self.finish("failed")
        else:
            raise ValueError("invalid phase")
        self.db.mark(i, action, **fields)
        self.acks += 1

    @staticmethod
    def age(stamp):
        return (datetime.now(UTC) - datetime.fromisoformat(stamp)).total_seconds()

    def dispatch(self):
        # Called under the service lock. Never wait for PUBACK in the network callback.
        for i, action, code in getattr(self.bus, "confirmations", lambda: [])():
            self.db.mark(
                i, action, broker_code=code, broker_at=now() if code < 128 else None
            )
        for row in self.db.commands():
            i, action = row["inspection_id"], row["action"]
            cmd = json.loads(row["payload"])
            start = action == "inspection"
            if start and (row["started"] or self.stopping):
                continue
            if not -2 <= self.age(cmd["event_time_utc"]) < 5:
                self.timeouts += 1
                if start and i == self.active:
                    self.request("normal", "stop", "timeout")
                else:
                    self.db.mark(i, action, terminal="timeout", finished=now())
                continue
            if start and (i != self.active or row["received"]):
                continue
            n = row["attempts"]
            if n >= 3 or (n and self.age(row["attempted"]) < n):
                continue
            if not self.bus.client.is_connected():
                continue
            self.db.mark(i, action, attempts=n + 1, attempted=now())
            self.retries += int(n > 0)
            if self.age(cmd["event_time_utc"]) >= 5:
                continue
            if self.bus.send("commands/" + action, cmd):
                self.db.mark(i, action, local_at=now())

    def watchdog(self):
        while not self.shutdown.wait(0.25):
            try:
                with self.lock:
                    if self.active and self.health()["robot"] == "offline":
                        self.request("normal", "stop", "disconnected")
                    elif self.active and time.monotonic() > self.deadline:
                        self.timeouts += 1
                        self.request("normal", "stop", "timeout")
                    self.dispatch()
            except sqlite3.Error:
                logging.error('{"event":"watchdog_storage_retry"}')
