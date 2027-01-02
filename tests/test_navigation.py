from types import SimpleNamespace

import pytest

from pm_robot.domain.navigation import arrived, lane_safe, route_safe, wait_action


@pytest.mark.parametrize(
    "bad", ["scan_age", "odom_age", "clearance", "stopped", "connected", "y"]
)
def test_reject_then_recover(bad):
    state = dict(
        x=0,
        y=0,
        clearance=0.89,
        scan_age=0.1,
        odom_age=0.1,
        stopped=False,
        connected=True,
    )
    assert lane_safe(**state)
    changed = dict(state)
    changed[bad] = {"clearance": 0.2, "stopped": True, "connected": False}.get(bad, 0.8)
    assert not lane_safe(**changed)
    assert lane_safe(**state)


def test_waypoint():
    assert not arrived(0.0, 0.0, 0.89, 20)
    assert not arrived(0.37, 0.0, 0.52, 2)
    assert not arrived(0.37, 0.0, 0.25, 5)
    assert arrived(0.37, 0.0, 0.52, 3)
    assert not route_safe([], 0.37)
    assert not route_safe([(0.1, 0.2), (0.37, 0)], 0.37)
    assert route_safe([(0, 0), (0.37, 0)], 0.37)


def test_cancel_timeout_and_retry():
    pending = SimpleNamespace(done=lambda: False)
    with pytest.raises(TimeoutError):
        wait_action(pending, lambda: True, lambda: 10, 10, lambda _: None)
    safe = iter([True, False])
    assert (
        wait_action(pending, lambda: next(safe), lambda: 1, 10, lambda _: None) is None
    )
    done = SimpleNamespace(done=lambda: True, result=lambda: "ok")
    assert wait_action(done, lambda: True, lambda: 1, 10, lambda _: None) == "ok"
