import pytest

from pm_robot.adapters.motors import GazeboDrive, MockDrive
from pm_robot.adapters.serial_device import frame


def test_v2():
    now = [1.0]
    d = MockDrive(lambda: now[0])

    def send(cmd, seq, **kw):
        return frame(dict(v=2, seq=seq, cmd=cmd, sent_ms=1000, **kw))

    with pytest.raises(ValueError):
        d.enable()
    d.reset(clear=True)
    d.receive(send("enable", 0))
    line = send("drive", 1, left=-0.2, right=0.4)
    d.receive(line)
    assert d.wheels == (-0.2, 0.4, -0.2, 0.4)
    for bad in (line, line[:-3]):
        with pytest.raises(ValueError):
            d.receive(bad)
        assert d.latched and not any(d.wheels)
    d.reset(clear=True)
    d.enable()
    d.drive(0.1, 0.1)
    now[0] = 2.0
    assert d.status()["latched"]
    with pytest.raises(ValueError):
        d.receive(send("heartbeat", 2))


def test_sim():
    events = []
    d = GazeboDrive(lambda linear, a: events.append((linear, a)), 0.4)
    d.reset(clear=True)
    d.enable()
    d.drive(-0.2, 0.2)
    assert events[-1] == (0.0, 1.0)
    d.disable()
    assert events[-1] == (0.0, 0.0)
