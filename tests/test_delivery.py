from types import SimpleNamespace

import pytest

from pm_robot import CFG
from pm_robot.adapters.gateway import Gateway
from pm_robot.domain.contracts import packet


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setenv("PM_GATEWAY", "fixture")
    monkeypatch.setitem(CFG, "samples", 1)
    g = Gateway()
    g.active = "i"
    g.messages = []
    g.bus = SimpleNamespace(
        client=SimpleNamespace(is_connected=lambda: True),
        send=lambda t, d: g.messages.append((t, d)) or True,
        state=lambda *_: None,
    )
    return g


@pytest.mark.parametrize(
    "case,expected",
    [
        ("approach", "stopped"),
        ("sampling", "stopped"),
        ("offline", "timeout"),
        ("cancel", "stopped"),
        ("lost", "disconnected"),
        ("obstacle", "blocked"),
        ("normal", "completed"),
        ("error", "failed"),
        ("serial", "disconnected"),
        ("slow", "timeout"),
    ],
)
def test_outcomes(rig, case, expected):
    g = rig

    def approach(*_):
        if case == "error":
            raise RuntimeError
        if case == "serial":
            raise ConnectionError
        if case == "slow":
            raise TimeoutError
        return 0.2 if case == "obstacle" else 1

    def read(*_):
        if case == "sampling":
            g.stop.set()
        return packet("i", 0, [1, 2, 30, 1, 7, 1])

    if case in ("approach", "lost"):
        if case == "approach":
            g.stop.set()
        else:
            g.bus.client.is_connected = lambda: False
    else:
        g.device = SimpleNamespace(approach=approach, read=read)
    if case in ("offline", "cancel"):
        g.stop.wait = lambda t: case == "cancel"
    g.run("i", "offline" if case == "cancel" else case)
    assert g.active is None and g.status == "idle"
    assert g.messages[-1][1]["status"] == expected
    if case == "sampling":
        assert len(g.messages) == 1
    if case in ("slow", "error", "serial"):
        assert g.emergency.is_set()
