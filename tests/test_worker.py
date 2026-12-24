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
