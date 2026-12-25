"""Simulation only. The ESP32 continues to reject v2 motion frames."""

import math
import time
from typing import Protocol

from .serial_device import decode


class Driver(Protocol):
    def enable(self): ...
    def disable(self): ...
    def drive(self, left: float, right: float): ...
    def stop(self): ...
    def emergency(self): ...
    def status(self) -> dict: ...


class MockDrive:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.latched = True
        self.enabled = False
        self.deadline = -1
        self.seq = 0
        self.ticks = None
        self.stop()

    def publish(self, left, right):
        self.wheels = (left, right, left, right)

    def stop(self):
        self.publish(0.0, 0.0)

    def disable(self):
        self.enabled = False
        self.stop()

    def emergency(self):
        self.latched = True
        self.disable()

    def reset(self, *, clear):
        if not clear or self.enabled:
            raise ValueError("unsafe reset")
        self.latched = False

    def enable(self):
        if self.latched:
            raise ValueError("latched")
        self.enabled = True
        self.heartbeat()

    def heartbeat(self):
        self.deadline = self.clock() + 0.3

    def poll(self):
        if self.enabled and self.clock() >= self.deadline:
            self.emergency()

    def drive(self, left, right):
        self.poll()
        if not self.enabled or not all(
            type(v) in (float, int) and math.isfinite(v) and abs(v) <= 1
            for v in (left, right)
        ):
            self.emergency()
            raise ValueError("disabled or invalid speed")
        self.publish(left, right)
        self.heartbeat()

    def status(self):
        self.poll()
        return dict(
            enabled=self.enabled,
            latched=self.latched,
            wheels=self.wheels,
            counts=self.ticks,
            link=self.clock() < self.deadline,
        )

    def receive(self, line):
        try:
            self.poll()
            cmd = decode(line, self.seq, version=2)
            if not 0 <= self.clock() * 1000 - cmd["sent_ms"] < 300:
                raise ValueError("expired")
            op = cmd["cmd"]
            if op == "drive":
                self.drive(cmd["left"], cmd["right"])
            elif op in ("stop", "disable", "enable", "heartbeat", "emergency"):
                getattr(self, op)()
            else:
                raise ValueError("invalid action")
            self.seq = (self.seq + 1) % 2**32
        except Exception:
            self.emergency()
            raise


class GazeboDrive(MockDrive):
    def __init__(self, publisher, track, clock=time.monotonic):
        if track <= 0:
            raise ValueError("simulation track required")
        self.publisher, self.track = publisher, track
        super().__init__(clock)

    def publish(self, left, right):
        super().publish(left, right)
        self.publisher((left + right) / 2, (right - left) / self.track)
