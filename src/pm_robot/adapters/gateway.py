import logging
import os
import signal
import sqlite3
import threading
import time
from contextlib import closing

import numpy as np

from pm_robot import CFG, MODE, now
from pm_robot.domain.contracts import command, validate

from .mqtt import Bus
from .simulation import Rover, sample


class Gateway:
    def __init__(self, device=None):
        if MODE == "hardware" and device is None:
            raise RuntimeError("device required")
        self.device = device
        self.status = "idle"
        self.active = None
        self.journal = os.getenv("PM_GATEWAY_DB", "gateway.db")
        self.stop = threading.Event()
        self.lost = threading.Event()
        self.stop_reason = "stopped"
        self.emergency = threading.Event()
        if device is not None:
            self.emergency.set()
            self.stop.set()
        self.interlock = threading.RLock()
        self.bus = Bus("gateway", ["commands/+"], self.receive)

        self.bus.on_loss = self.disconnected

    def disconnected(self):
        self.lost.set()
        self.stop.set()
        if self.device is not None:
            self.emergency.set()

    def ack(self, i, action, phase, reason=None):
        self.bus.send(
            "results/inspection",
            dict(
                inspection_id=i, action=action, phase=phase, time=now(), reason=reason
            ),
        )

    @property
    def reported(self):
        return "emergency_stopped" if self.emergency.is_set() else self.status

    def latch(self, enable):
        with self.interlock:
            if enable:
                self.emergency.set()
                self.stop.set()
            elif self.active or (
                self.device is not None
                and (not self.bus.client.is_connected() or not self.device.reset_safe())
            ):
                return False
            else:
                self.emergency.clear()
            self.bus.state(self.reported)
            return True

    def receive(self, topic, d):
        with self.interlock:
            self.command(topic, d)

    def reserve(self, i):
        # A crash after commit can lose a start, but cannot authorize a second one.
        with closing(sqlite3.connect(self.journal, timeout=1)) as db, db:
            db.execute(
                "create table if not exists seen(id text primary key, stamp integer)"
            )
            db.execute("delete from seen where stamp<unixepoch()-86400")
            return (
                db.execute(
                    "insert or ignore into seen values(?,unixepoch())", (i,)
                ).rowcount
                == 1
            )

    def command(self, topic, d):
        validate(d, command)
        i = d["inspection_id"]
        if topic != "commands/" + d["action"]:
            raise ValueError("action mismatch")
        if d["action"] == "stop":
            if self.active != i:
                self.reserve(i)
            if self.active == i:
                self.stop_reason = d.get("reason", "stopped")
                self.stop.set()
                self.ack(i, "stop", "received")
                self.ack(i, "stop", "started")
                self.ack(i, "stop", "completed")
            else:
                self.ack(i, "stop", "rejected", "inactive")
        elif not self.reserve(i):
            self.ack(i, "inspection", "duplicate", "already reserved")
        elif (
            not self.emergency.is_set()
            and not self.active
            and (MODE == "simulation" or d["scenario"] == "normal")
        ):
            self.active = i
            self.stop.clear()
            self.lost.clear()
            self.stop_reason = "stopped"
            try:
                self.ack(i, "inspection", "received")
                threading.Thread(
                    target=self.run, args=(i, d["scenario"]), daemon=True
                ).start()
            except Exception:
                self.active = None
                self.ack(i, "inspection", "rejected", "worker unavailable")
                raise
        else:
            self.ack(i, "inspection", "rejected", "busy, latched or unsupported")

    def run(self, i, fault):
        result = "failed"
        internal_fault = False
        try:
            if self.stop.is_set() or not self.bus.client.is_connected():
                return
            self.status = "moving"
            self.ack(i, "inspection", "started")
            rover = Rover()
            rng = np.random.default_rng()
            distance = 1.0
            if self.device:
                distance = self.device.approach(self.stop, fault)
            else:
                for _ in range(10):
                    if self.stop.wait(0.1) or not self.bus.client.is_connected():
                        return
                    distance = 0.2 if fault == "obstacle" else 1 - rover.x
                    rover.step(0.4, 0.4, 0.1, distance)
                    if distance < 0.35:
                        break
                rover.step(0, 0, 0, distance)
            if self.stop.is_set():
                result = "stopped"
                return
            if distance < 0.35:
                result = "blocked"
                return
            self.status = "sampling"
            if fault == "offline":
                result = self.stop_reason if self.stop.wait(12) else "timeout"
                return
            start = time.monotonic()
            for n in range(CFG["samples"]):
                if self.stop.wait(max(0, start + n / CFG["hz"] - time.monotonic())):
                    result = "stopped"
                    return
                p = (
                    self.device.read(i, n, fault)
                    if self.device
                    else sample(i, n, fault, rng, distance)
                )
                if self.stop.is_set() or not self.bus.client.is_connected():
                    return
                if (
                    p["measurements"].get("obstacle_distance", {}).get("value", 0)
                    is None
                    or p["measurements"]["obstacle_distance"]["value"] < 0.35
                ):
                    result = "blocked"
                    return
                if not self.bus.send("telemetry", p):
                    result = "disconnected"
                    return
            result = "completed"
        except Exception as exc:
            result = (
                "timeout"
                if isinstance(exc, TimeoutError)
                else "disconnected"
                if isinstance(exc, ConnectionError)
                else "failed"
            )
            internal_fault = not self.stop.is_set()
            if self.device is not None:
                self.latch(True)
            logging.error("inspection failed %s", type(exc).__name__)
        finally:
            with self.interlock:
                if self.lost.is_set() or not self.bus.client.is_connected():
                    result = "disconnected"
                elif self.stop.is_set() and not internal_fault:
                    result = self.stop_reason
                self.status = "idle"
                self.active = None
            self.bus.send(
                "results/inspection",
                dict(
                    inspection_id=i,
                    status=result,
                    time=now(),
                    reason=None if result == "completed" else result,
                ),
            )
            self.bus.state(self.reported)

    def serve(self):
        self.bus.start()
        ending = threading.Event()
        requested = threading.Event()
        if MODE == "hardware" and hasattr(signal, "SIGUSR1"):
            signal.signal(signal.SIGUSR1, lambda *_: requested.set())
            signal.signal(signal.SIGUSR2, lambda *_: self.latch(True))
        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM, lambda *_: ending.set())
        try:
            while not ending.wait(0.5):
                if not self.bus.client.is_connected():
                    self.lost.set()
                    self.stop.set()
                    if self.device is not None:
                        self.emergency.set()
                if requested.is_set():
                    requested.clear()
                    self.latch(False)
                if MODE == "hardware" and not self.device.port.is_open:
                    raise ConnectionError("serial port lost")
                info = {}
                if MODE == "hardware":
                    info["pi"] = os.getenv("PM_GATEWAY_KIND") == "pi"
                    info["serial"] = (
                        "recent"
                        if self.device.connected
                        and time.monotonic() - self.device.reply_time < 2
                        else "stale"
                        if self.device.connected
                        else "unconfirmed"
                    )
                self.bus.state(self.reported, **info)
        finally:
            self.stop.set()
            if MODE == "hardware":
                self.device.port.close()
            self.bus.state("offline")
            self.bus.client.disconnect()
            self.bus.client.loop_stop()
