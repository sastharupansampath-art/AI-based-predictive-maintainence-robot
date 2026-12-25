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


def test_wrap():
    from math import pi

    from pm_robot.domain.encoder import Wheels

    w = Wheels(10, 2, 0.1, 100)
    a = [2**32 - 2, 0, 0, 0]
    assert w.update(a, 0.0, 0.0) is None
    a[0] = 1
    f = w.update(a, 0.1, 0.1)
    assert f["rotation_rad"][0] == pytest.approx(0.3 * pi)
    assert f["speed_m_s"][0] == pytest.approx(0.3 * pi)
    for counts, t, now in [
        ([0] * 4, 0.2, 0.2),
        ([1] * 4, 0.3, 2.0),
        ([-1] * 4, 0.3, 0.3),
    ]:
        with pytest.raises(ValueError):
            w.update(counts, t, now)
    with pytest.raises(ValueError):
        Wheels(None, None, None, None)


def test_station():
    from pm_robot.domain.station import matches_station

    assert matches_station(0.0, 0.0, 0.89)
    assert matches_station(0.38, 0.0, 0.51)
    assert not matches_station(0.0, 0.0, 0.5)
    assert not matches_station(0.38, 0.2, 0.51)
    assert not matches_station(0.7, 0.0, 0.19)
