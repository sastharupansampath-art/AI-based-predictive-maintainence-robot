import json
import os
import secrets
from binascii import crc_hqx

import serial

from pm_robot.domain.contracts import packet


def frame(data: dict) -> bytes:
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    return payload + b"*%04X\n" % crc_hqx(payload, 65535)


def decode(line: bytes, seq: int) -> dict:
    data, sep, checksum = line.partition(b"*")
    if len(line) > 512 or not sep or checksum != b"%04X\n" % crc_hqx(data, 65535):
        raise ValueError("serial CRC")
    msg = json.loads(data)
    if not isinstance(msg, dict) or msg.get("v") != 1 or msg.get("seq") != seq:
        raise ValueError("unexpected reply")
    return msg


class Bench:
    """Stationary inspection only. No drive commands."""

    def __init__(self):
        self.port = serial.Serial(
            os.environ["PM_SERIAL"], 115200, timeout=0.4, write_timeout=0.2
        )

    def exchange(self, action):
        seq = secrets.randbits(31)
        self.port.reset_input_buffer()
        self.port.write(frame(dict(v=1, seq=seq, cmd=action)))
        return decode(self.port.read_until(b"\n", 513), seq)

    def approach(self, stop, fault):
        self.exchange("STOP")
        return self.exchange("SAMPLE")["values"][-1] or 0.0

    def read(self, i, n, fault):
        msg = self.exchange("SAMPLE")
        p = packet(i, n, msg["values"], "esp32")
        p["sample_window_ms"] = msg["ms"]
        return p
