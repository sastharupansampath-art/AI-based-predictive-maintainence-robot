from types import SimpleNamespace

import pytest

from pm_robot.adapters.mqtt import PREFIX, Bus
from pm_robot.adapters.sql import Store
from pm_robot.application.service import Service


def test_dead_letter(tmp_path, monkeypatch):
    monkeypatch.setenv("PM_API", "testing")
    db = Store(tmp_path / "test")
    s = Service(db)
    bus = Bus("api", ["state", "telemetry"], s.receive, db.reject)
    for payload in (b"{", b"[]", b"{}"):
        bus.client.on_message(
            None,
            None,
            SimpleNamespace(payload=payload, topic=PREFIX + "telemetry", retain=False),
        )
    assert bus.errors == 3
    with db.connect() as conn:
        assert len(conn.execute("select * from rejected").fetchall()) == 3
    with pytest.raises(ValueError):
        s.receive(
            "state", dict(mode="simulation", status="idle", time="2000-01-01T00:00:00Z")
        )
    db.start("abc", "normal")
    s.active = "abc"
    s.receive("results/inspection", dict(inspection_id="abc", status="completed"))
    assert db.rows("inspections")[0]["status"] == "incomplete"


def test_interlock(monkeypatch, tmp_path):
    monkeypatch.setenv("PM_GATEWAY_DB", str(tmp_path / "gateway.db"))
    from pm_robot import IDENT, now
    from pm_robot.adapters.gateway import Gateway

    monkeypatch.setenv("PM_GATEWAY", "testing")
    gateway = Gateway()
    assert gateway.latch(True)
    gateway.receive(
        "commands/inspection",
        dict(
            IDENT,
            inspection_id="test",
            action="inspection",
            scenario="normal",
            event_time_utc=now(),
        ),
    )
    assert (
        gateway.stop.is_set()
        and gateway.active is None
        and gateway.reported == "emergency_stopped"
    )
    gateway.active = "test"
    assert not gateway.latch(False)
    gateway.active = None
    assert gateway.latch(False)


def test_startup_latch(monkeypatch, tmp_path):
    monkeypatch.setenv("PM_GATEWAY_DB", str(tmp_path / "gateway.db"))
    from pm_robot.adapters.gateway import Gateway

    monkeypatch.setenv("PM_GATEWAY", "testing")
    device = SimpleNamespace(reset_safe=lambda: False)
    gateway = Gateway(device)
    assert gateway.emergency.is_set() and gateway.stop.is_set()
    gateway.bus = SimpleNamespace(
        client=SimpleNamespace(is_connected=lambda: True), state=lambda _: None
    )
    assert not gateway.latch(False)
    device.reset_safe = lambda: True
    assert gateway.latch(False)
    assert gateway.stop.is_set()
    gateway.latch(True)
    gateway.bus.client.is_connected = lambda: False
    assert not gateway.latch(False)
