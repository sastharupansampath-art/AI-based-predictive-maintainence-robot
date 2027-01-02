from types import SimpleNamespace

import pytest

from pm_robot import CFG
from pm_robot.adapters.gateway import Gateway
from pm_robot.domain.contracts import packet


@pytest.fixture
def rig(monkeypatch, tmp_path):
    monkeypatch.setenv("PM_GATEWAY_DB", str(tmp_path / "journal"))
    monkeypatch.setenv("PM_GATEWAY", "fixture")
    monkeypatch.setitem(CFG, "samples", 1)
    g = Gateway()
    from pm_robot import IDENT, now

    g.journal.reserve(
        dict(
            IDENT,
            inspection_id="i",
            action="inspection",
            scenario="normal",
            event_time_utc=now(),
        )
    )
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
        assert all(topic != "telemetry" for topic, _ in g.messages)
    if case in ("slow", "error", "serial"):
        assert g.emergency.is_set()


def test_transport(monkeypatch):
    import sqlite3

    from pm_robot.adapters.mqtt import PREFIX, Bus

    monkeypatch.setenv("PM_API", "fixture")

    def broken(*_):
        raise sqlite3.OperationalError()

    bus = Bus("api", ["telemetry"], broken)
    acks = []
    msg = SimpleNamespace(
        topic=PREFIX + "telemetry", payload=b"{}", retain=False, mid=1, qos=1
    )
    client = SimpleNamespace(ack=lambda *a: acks.append(a) or 0)
    bus.client.on_message(client, None, msg)
    assert bus.storage_errors == 1 and not acks and not bus.delivered
    good = Bus("api", ["telemetry"], lambda *_: None)
    good.client.on_message(client, None, msg)
    assert good.delivered == 1 and acks == [(1, 1)]
    d = dict(inspection_id="a", action="inspection")
    assert not bus.send("commands/inspection", d)
    bus.client.is_connected = lambda: True
    bus.client.publish = lambda *a, **kw: SimpleNamespace(rc=0, mid=7)
    assert bus.send("commands/inspection", d) and bus.broker_acks == 0
    bus.client.on_publish(
        None, None, 7, SimpleNamespace(is_failure=True, value=135), None
    )
    assert (
        list(bus.confirmations()) == [("a", "inspection", 135)] and not bus.broker_acks
    )


def test_gateway_restart(rig, tmp_path, monkeypatch):
    from pm_robot import IDENT, now

    calls = []
    monkeypatch.setattr("threading.Thread.start", lambda t: calls.append(t))

    cmd = dict(
        IDENT,
        inspection_id="once",
        event_time_utc=now(),
        scenario="normal",
        action="inspection",
    )
    rig.active = None
    rig.receive("commands/inspection", cmd)
    rig.receive("commands/inspection", cmd)
    restarted = Gateway()

    restarted.bus = rig.bus
    restarted.receive("commands/inspection", cmd)
    assert len(calls) == 1 and rig.messages[-1][1]["status"] == "interrupted"
    restarted.receive("commands/stop", dict(cmd, inspection_id="cancel", action="stop"))
    restarted.receive("commands/inspection", dict(cmd, inspection_id="cancel"))
    assert len(calls) == 1


@pytest.mark.parametrize("pg", [False, True])
def test_outbox(tmp_path, pg):
    import os

    from pm_robot import now
    from pm_robot.adapters.sql import Store
    from pm_robot.application.service import Service

    if pg and not os.getenv("PM_TEST_PG"):
        pytest.skip("needs PostgreSQL")
    db = Store(os.environ["PM_TEST_PG"] if pg else tmp_path / "outbox")
    s = Service(db)
    sent = []
    s.bus = SimpleNamespace(
        client=SimpleNamespace(is_connected=lambda: True),
        send=lambda _, d: sent.append(d) or len(sent) > 1,
    )
    s.receive("state", dict(mode="simulation", status="idle", time=now()))
    i = s.request("normal")[0]["inspection_id"]
    assert not db.commands(i)[0]["local_at"]
    db.mark(i, "inspection", attempted="2000-01-01T00:00:00Z")
    s.dispatch()
    assert sent[-1] == sent[-2] and db.commands(i)[0]["local_at"]
    ack = dict(time=now(), action="inspection", inspection_id=i, phase="received")
    with pytest.raises(ValueError):
        s.receive("results/inspection", dict(ack, inspection_id="unknown"))
    for phase in ["received", "received", "started"]:
        s.receive("results/inspection", dict(ack, phase=phase))
    assert s.acks == 2 and s.duplicates == 1
    r = Service(db)
    r.bus = s.bus
    r.dispatch()
    assert (
        sent[-1]["action"] == "stop" and db.commands(i)[0]["terminal"] == "interrupted"
    )
    r.receive("results/inspection", ack)
    assert r.active is None and db.rows("inspections", i)[0]["status"] == "interrupted"
    r.receive("results/inspection", dict(ack, action="stop", phase="completed"))
    assert not db.commands()


def test_ack_timeout_and_stop(tmp_path, rig):
    from pm_robot import now
    from pm_robot.adapters.sql import Store
    from pm_robot.application.service import Service

    s = Service(Store(tmp_path / "db"))
    s.bus = rig.bus
    s.receive("state", dict(mode="simulation", status="idle", time=now()))
    i = s.request("normal")[0]["inspection_id"]
    s.age = lambda _: 6
    s.dispatch()
    assert not s.active and s.db.commands(i)[0]["terminal"] == "timeout"
    assert len(rig.messages) == 1
    s.age = lambda _: 0
    i = s.request("normal")[0]["inspection_id"]
    s.request("normal", "stop")
    assert s.active == i
    s.receive("results/inspection", dict(inspection_id=i, status="stopped"))
    with pytest.raises(ValueError):
        s.receive("telemetry", packet(i, 0, [1, 2, 30, 1, 7, 1]))
    assert s.db.rows("inspections", i)[0]["status"] == "stopped"


def test_rejected_or_late_ack(tmp_path, rig):
    from pm_robot import now
    from pm_robot.adapters.sql import Store
    from pm_robot.application.service import Service

    s = Service(Store(tmp_path / "db"))
    s.bus = rig.bus
    s.receive("state", dict(mode="simulation", status="idle", time=now()))
    i = s.request("normal")[0]["inspection_id"]
    rejection = dict(
        time=now(),
        action="inspection",
        inspection_id=i,
        phase="rejected",
        reason="latched",
    )
    s.receive("results/inspection", rejection)
    assert s.db.commands(i)[0]["reason"] == "latched"
    s.receive("results/inspection", dict(rejection, phase="started"))
    assert s.active is None and s.db.rows("inspections", i)[0]["status"] == "failed"


def test_bounded_attempts(tmp_path, rig):
    from pm_robot import now
    from pm_robot.adapters.sql import Store
    from pm_robot.application.service import Service

    s = Service(Store(tmp_path / "db"))
    s.bus = rig.bus
    s.receive("state", dict(mode="simulation", status="idle", time=now()))
    i = s.request("normal")[0]["inspection_id"]
    for _ in range(6):
        s.db.mark(i, "inspection", attempted="2000-01-01T00:00:00Z")
        s.dispatch()
    assert len(rig.messages) == 3 and s.retries == 2
    rig.disconnected()
    rig.run("i", "normal")
    assert rig.messages[-1][1]["status"] == "disconnected"


def test_stop_telemetry_rejected_with_reason(tmp_path, monkeypatch, caplog):
    from pm_robot.adapters.mqtt import PREFIX, Bus
    from pm_robot.adapters.sql import Store
    from pm_robot.application.service import Service

    monkeypatch.setenv("PM_API", "fixture")
    service = Service(Store(tmp_path / "db"))
    service.stopping = True
    rejected = []
    bus = Bus("api", ["telemetry"], service.receive, lambda *row: rejected.append(row))
    msg = SimpleNamespace(
        topic=PREFIX + "telemetry", qos=1, mid=1, retain=False, payload=b"{}"
    )
    client = SimpleNamespace(ack=lambda *_: 0)
    bus.client.on_message(client, None, msg)
    assert rejected == [("telemetry", "TelemetryDuringStop")]
    assert "TelemetryDuringStop" in caplog.text
    assert bus.errors == 1 and bus.delivered == 0
