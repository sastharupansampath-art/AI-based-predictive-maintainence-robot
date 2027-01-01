import logging
import os
import signal
import sqlite3
import threading
import time

import numpy as np

from pm_robot import CFG, MODE
from pm_robot.domain.contracts import command

from .journal import Journal
from .mqtt import Bus
from .simulation import Rover, sample


class Gateway:
    def __init__(self, device=None):
        if MODE == "hardware" and device is None:
            raise RuntimeError("device required")
        self.device = device
        self.status = "idle"
        self.active = None
        self.journal = Journal(os.getenv("PM_GATEWAY_DB", "gateway.db"))
        self.stop = threading.Event()
        self.lost = threading.Event()
        self.stop_reason = "stopped"
        self.emergency = threading.Event()
        if device is not None:
            self.emergency.set()
            self.stop.set()
        self.interlock = threading.RLock()
        self.bus = Bus("gateway", ["commands/+"], self.receive, self.journal.reject)

        self.bus.on_loss = self.disconnected

    def disconnected(self):
        self.lost.set()
        self.stop.set()
        if self.device is not None:
            self.emergency.set()

    def publish(self, event):
        self.bus.send("results/inspection", event)

    def replay(self):
        if self.bus.client.is_connected():
            for event in self.journal.pending():
                self.publish(event)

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

    def command(self, topic, d):
        if topic == "commands/confirm":
            self.journal.confirm(d)
            return
        command.validate(d)
        i, action = d["inspection_id"], d["action"]
        if topic != "commands/" + action:
            raise ValueError("action mismatch")
        reason = None
        if action == "stop":
            if self.active != i:
                reason = "inactive"
        elif (
            self.emergency.is_set()
            or self.active
            or (MODE != "simulation" and d["scenario"] != "normal")
        ):
            reason = "busy, latched or unsupported"
        try:
            fresh, event = self.journal.reserve(d, reason)
            self.publish(event)
            if not fresh:
                return
            if action == "stop":
                self.publish(self.journal.advance(i, action, "started"))
                self.stop_reason = d.get("reason", "stopped")
                self.stop.set()
                self.publish(self.journal.advance(i, action, "completed"))
                return
        except sqlite3.Error:
            if action == "stop" and self.active == i:
                self.stop.set()
            raise
        self.active = i
        self.stop.clear()
        self.lost.clear()
        self.stop_reason = "stopped"
        try:
            threading.Thread(
                target=self.run, args=(i, d["scenario"]), daemon=True
            ).start()
        except Exception:
            self.active = None
            self.publish(
                self.journal.advance(i, action, "rejected", "worker unavailable")
            )
            raise

    def run(self, i, fault):
        result = "failed"
        internal_fault = False
        try:
            if self.stop.is_set() or not self.bus.client.is_connected():
                return
            self.publish(self.journal.advance(i, "inspection", "started"))
            if self.stop.is_set() or not self.bus.client.is_connected():
                return
            self.status = "moving"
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
                try:
                    event = self.journal.advance(
                        i,
                        "inspection",
                        result,
                        None if result == "completed" else result,
                    )
                except sqlite3.Error:
                    self.latch(True)
                    logging.exception("terminal storage failure")
                    return
            self.publish(event)
            self.bus.state(self.reported)

    def serve(self, ending=None):
        self.bus.start()
        ending = ending or threading.Event()
        requested = threading.Event()
        if MODE == "hardware" and hasattr(signal, "SIGUSR1"):
            signal.signal(signal.SIGUSR1, lambda *_: requested.set())
            signal.signal(signal.SIGUSR2, lambda *_: self.latch(True))
        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM, lambda *_: ending.set())
        try:
            next_check = 0
            while not ending.wait(0.5):
                if time.monotonic() >= next_check:
                    self.journal.check_space()
                    next_check = time.monotonic() + 300
                if not self.bus.client.is_connected():
                    self.lost.set()
                    self.stop.set()
                    if self.device is not None:
                        self.emergency.set()
                try:
                    self.replay()
                except sqlite3.Error:
                    self.latch(True)
                    logging.error("gateway journal unavailable")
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
