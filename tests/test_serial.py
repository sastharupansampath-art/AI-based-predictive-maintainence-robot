import pytest

from pm_robot.adapters.serial_device import decode, frame


def test_serial():
    data = {"v": 1, "seq": 23, "cmd": "STOP"}
    line = frame(data)
    assert decode(line, 23) == data
    for malformed in [
        line[:-1],
        line.replace(b"STOP", b"READ"),
        frame(dict(data, v=2)),
        frame(dict(data, seq=24)),
    ]:
        with pytest.raises(ValueError):
            decode(malformed, 23)


def test_serial_ports(monkeypatch):
    import os
    import threading

    import serial

    from pm_robot.adapters.serial_device import Bench

    if not hasattr(os, "openpty"):
        pytest.skip("POSIX pseudo terminal")
    master, slave = os.openpty()
    monkeypatch.setenv("PM_SERIAL", os.ttyname(slave))
    board = Bench()

    def respond():
        for n in range(3):
            line = os.read(master, 512)
            request = decode(line, (start + n + 1) % 2**32)
            reply = dict(
                v=1,
                seq=request["seq"],
                ticks=[0] * 4,
                ms=80,
                values=[0, 0, 30, 1, 7, 0.6],
            )
            if n == 2:
                reply["values"][0] = True
            os.write(master, frame(reply))

    start = board.seq
    worker = threading.Thread(target=respond, daemon=True)
    worker.start()
    assert board.approach(None, None) == 0.6
    with pytest.raises(ValueError):
        board.read("i", 0, "normal")
    worker.join(1)
    with pytest.raises(TimeoutError):
        board.exchange("SAMPLE")
    os.close(master)
    with pytest.raises(serial.SerialException):
        board.exchange("STOP")
    board.port.close()
    os.close(slave)


def test_diagnostics():
    from pm_robot.adapters.serial_device import Bench
    from pm_robot.domain.contracts import telemetry

    board = Bench.__new__(Bench)
    from pm_robot.domain.calibration import record

    board.calibration = record()
    board.diagnostics = {
        "ticks": [0, 2**32 - 1, 5, 3],
        "missing": 1,
        "invalid": 2,
        "span_us": 45000,
        "samples": 24,
        "reset": 2,
    }
    board.exchange = lambda action: dict(
        board.diagnostics, ms=77, values=[0, 0, 20, 0.5, 7, 0.6]
    )
    d = board.read("test", 0, "normal")
    telemetry.validate(d)
    assert d["measurements"]["temperature"]["quality"] == "invalid"
    assert d["measurements"]["vibration_peak"]["value"] is None
    assert d["diagnostics"]["ticks"][1] == 2**32 - 1


def test_reset_and_recovery(monkeypatch):
    import json

    from pm_robot.adapters.serial_device import Bench

    class Device:
        def __init__(self, *args, **kwargs):
            self.synced = False
            self.fault = ""

        def reset_input_buffer(self):
            pass

        def write(self, line):
            d = json.loads(line.partition(b"*")[0])
            self.req = decode(line, d["seq"])

        def read_until(self, *args):
            if self.req["cmd"] == "STOP":
                self.synced = True
            if not self.synced:
                return b""
            raw = dict(
                v=1,
                seq=self.req["seq"],
                ms=77,
                ticks=[0] * 4,
                reset=3,
                values=[1, 2, 30, 1, 7, 0.6],
            )
            if self.fault == "seq":
                raw["seq"] += 1
            if self.fault == "missing":
                raw["missing"] = 1
            if self.fault == "timeout":
                raw["echo_timeout"] = True
            if self.fault == "crc":
                return frame(raw)[:-2]
            return frame(raw)

    monkeypatch.setattr("serial.Serial", Device)
    monkeypatch.setenv("PM_SERIAL", "fixture")
    b = Bench()
    assert b.reset_safe()
    for bad in ("seq", "crc"):
        b.port.fault = bad
        with pytest.raises(ValueError):
            b.read("t", 0, "normal")
        assert not b.connected
    b.port.fault = "timeout"
    assert not b.reset_safe()
    b.port.fault = "missing"
    assert (
        b.read("t", 1, "normal")["measurements"]["vibration_rms"]["quality"]
        == "missing"
    )
    b.port.synced = False
    with pytest.raises(TimeoutError):
        b.read("t", 2, "normal")
    b.port.fault = ""
    assert b.reset_safe()
    assert b.read("t", 3, "normal")["diagnostics"]["host_errors"] == 3
