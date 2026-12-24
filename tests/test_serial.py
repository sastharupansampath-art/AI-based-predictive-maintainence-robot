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
