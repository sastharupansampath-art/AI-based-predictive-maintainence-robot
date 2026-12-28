import logging
import sqlite3
import threading
import time
from datetime import UTC, datetime
from uuid import uuid4

from pm_robot import CFG, IDENT, MODE, now
from pm_robot.domain.assessment import Engine
from pm_robot.domain.contracts import command

from .ports import Repository


class Service:
    def __init__(self, db: Repository):
        self.db = db
        self.engine = Engine()
        self.acks = self.duplicates = self.retries = self.timeouts = 0
        self.latency = None
        self.state = "offline"
        self.last = 0
        self.serial = "unknown"
        self.pi = False
        self.lock = threading.RLock()
        self.active = None
        for row in db.rows("inspections", limit=1):
            if row["status"] == "running":
                db.finish(row["inspection_id"], "interrupted")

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
                    self.db.start(i, scenario, lease)
                except sqlite3.IntegrityError:
                    return {"error": "inspection conflict"}, 409
                self.active = i
                self.deadline = time.monotonic() + 15
            if not self.bus.send("commands/" + action, cmd):
                self.finish("disconnected")
                return {"error": "disconnected"}, 503
            if action == "stop":
                self.finish(reason)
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
                a = self.db.save(d, self.engine)
                self.deadline = time.monotonic() + 4
                return a
            elif (
                self.active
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
                status = d["status"]
                if (
                    status == "completed"
                    and len(self.db.rows("telemetry", self.active, CFG["samples"]))
                    != CFG["samples"]
                ):
                    status = "incomplete"
                self.finish(status)
            else:
                raise ValueError("unexpected result")

    def acknowledge(self, i, d):
        if self.active != i or d["action"] != "inspection":
            raise ValueError("unknown command")
        self.acks += 1
        self.duplicates += int(d["phase"] == "duplicate")
        if d["phase"] == "rejected":
            self.finish("failed")

    def watchdog(self):
        while True:
            time.sleep(0.25)
            try:
                with self.lock:
                    if self.active and self.health()["robot"] == "offline":
                        self.request("normal", "stop", "disconnected")
                    elif self.active and time.monotonic() > self.deadline:
                        self.request("normal", "stop", "timeout")
            except sqlite3.Error:
                logging.error('{"event":"watchdog_storage_retry"}')
