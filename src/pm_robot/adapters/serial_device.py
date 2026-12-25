import json
import math
import os
import secrets
import time
from binascii import crc_hqx

import serial

from pm_robot.domain.calibration import apply, record
from pm_robot.domain.contracts import packet

PORT_ERRORS = (OSError,)
if os.name == "posix":
    import termios

    PORT_ERRORS += (termios.error,)


def frame(data: dict) -> bytes:
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    return payload + b"*%04X\n" % crc_hqx(payload, 65535)


def decode(line: bytes, seq: int, *, version=1) -> dict:
    data, sep, checksum = line.partition(b"*")
    if len(line) > 512 or not sep or checksum != b"%04X\n" % crc_hqx(data, 65535):
        raise ValueError("serial CRC")
    msg = json.loads(data)
    if (
        not isinstance(msg, dict)
        or type(msg.get("v")) is not int
        or type(msg.get("seq")) is not int
        or msg.get("v") != version
        or msg.get("seq") != seq
    ):
        raise ValueError("unexpected reply")
    return msg


class Bench:
    """Stationary inspection only. No drive commands."""

    def __init__(self):
        self.calibration = record()
        self.seq = secrets.randbits(32)
        self.ticks = None
        self.feedback = None
        self.errors = 0
        self.connected = False
        self.reply_time = 0
        self.diagnostics = {}
        self.port = serial.Serial(
            os.environ["PM_SERIAL"], 115200, timeout=0.4, write_timeout=0.2
        )

    def exchange(self, action):
        try:
            result = self._exchange(action)
            self.connected = True
            self.reply_time = time.monotonic()
            return result
        except (ValueError, OSError, serial.SerialException):
            self.errors += 1
            self.connected = False
            raise

    def _exchange(self, action):
        if action not in ("STOP", "SAMPLE"):
            raise ValueError("unknown command")
        self.seq = (self.seq + 1) % 2**32
        seq = self.seq
        try:
            self.port.reset_input_buffer()
            self.port.write(frame(dict(v=1, seq=seq, cmd=action)))
            line = self.port.read_until(b"\n", 513)
        except PORT_ERRORS as exc:
            self.port.close()
            raise serial.SerialException("serial connection lost") from exc
        if not line:
            raise TimeoutError("ESP32 did not respond")
        msg = decode(line, seq)
        if action == "SAMPLE":
            values = msg.get("values")
            ticks = msg.get("ticks")
            if (
                not isinstance(values, list)
                or len(values) != 6
                or any(
                    v is not None
                    and (
                        type(v) not in (int, float)
                        or not math.isfinite(v)
                        or not -1000 <= v <= 10000
                    )
                    for v in values
                )
            ):
                raise ValueError("invalid sample")
            if (
                not isinstance(ticks, list)
                or len(ticks) != 4
                or not all(type(t) is int and 0 <= t < 2**32 for t in ticks)
            ):
                raise ValueError("bad encoder counts")
            if type(msg.get("ms")) is not int or not 0 < msg["ms"] <= 300:
                raise ValueError("bad window")
            self.ticks = ticks
            if self.feedback:
                self.feedback(ticks)
            self.diagnostics = {
                k: msg[k]
                for k in "missing invalid reset ticks ms samples span_us jitter_us firmware echo_timeout rx_errors".split()
                if k in msg
            }
            self.diagnostics["host_errors"] = self.errors
            if (
                msg.get("echo_timeout")
                or msg.get("missing", 0) & 8
                or not (0 < (values[-1] or 0) <= 24000 * 0.0001715)
            ):
                values[-1] = None
        return msg

    def reset_safe(self):
        return self.approach(None, None) >= 0.35

    def approach(self, stop, fault):
        self.exchange("STOP")
        return self.exchange("SAMPLE")["values"][-1] or 0.0

    def read(self, i, n, fault):
        msg = self.exchange("SAMPLE")
        p = packet(i, n, msg["values"], "esp32")
        p["sample_window_ms"] = msg["ms"]
        p["diagnostics"] = self.diagnostics.copy()
        for name, bit in zip(p["measurements"], [1, 1, 2, 4, 4, 8], strict=True):
            m = p["measurements"][name]
            if msg.get("invalid", 0) & bit:
                m.update(quality="invalid", value=None)
            elif msg.get("missing", 0) & bit:
                m.update(quality="missing", value=None)
        apply(p, *self.calibration)
        return p
