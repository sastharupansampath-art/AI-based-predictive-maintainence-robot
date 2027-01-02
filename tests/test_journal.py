import json
import os
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from pm_robot import CFG, IDENT, now
from pm_robot.adapters.gateway import Gateway
from pm_robot.adapters.mqtt import PREFIX
from pm_robot.adapters.sql import Store
from pm_robot.application.service import Service


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    monkeypatch.setenv("PM_GATEWAY", "fixture")
    monkeypatch.setenv("PM_GATEWAY_DB", str(tmp_path / "gateway.db"))
    monkeypatch.setitem(CFG, "samples", 1)
    g = Gateway()
    g.bus.client.is_connected = lambda: True
    g.messages = []
    g.bus.send = lambda t, d: g.messages.append(d) or True
    return g


def cmd(i="unique"):
    return dict(
        IDENT,
        inspection_id=i,
        action="inspection",
        scenario="normal",
        event_time_utc=now(),
    )


def query(g, sql):
    with g.journal.transaction() as db:
        return db.execute(sql).fetchall()


def test_lifecycle_inflight_and_lost_receipt(gateway, monkeypatch):
    g = gateway
    d = cmd()
    moving = threading.Event()
    resume = threading.Event()
    finished = threading.Event()
    runs = []

    def approach(*_):
        runs.append(query(g, "select phase from lifecycle"))
        moving.set()
        assert resume.wait(3)
        return 0.2

    g.device = SimpleNamespace(approach=approach)

    def send(topic, event):
        if topic == "results/inspection":
            assert json.loads(query(g, "select event from lifecycle")[0][0]) == event
            if event.get("phase") == "received":
                return False
            g.messages.append(event)
            if "status" in event:
                finished.set()
        return True

    g.bus.send = send
    g.receive("commands/inspection", d)
    assert moving.wait(3)
    g.receive("commands/inspection", d)
    assert g.messages[0] == g.messages[1] and g.messages[0]["phase"] == "started"
    with pytest.raises(ValueError, match="conflict"):
        g.receive("commands/inspection", dict(d, scenario="load"))
    resume.set()
    assert finished.wait(3)
    g.receive("commands/inspection", d)
    assert g.messages[-1] == g.messages[-2] and g.messages[-1]["status"] == "blocked"
    assert runs == [[("started",)]]
    assert query(g, "select phase from transitions order by rowid") == [
        ("received",),
        ("started",),
        ("blocked",),
    ]


@pytest.mark.parametrize("phase", ["received", "started", "completed"])
def test_restart_replay(gateway, phase):
    d = cmd()
    journal = gateway.journal
    journal.reserve(d)
    if phase != "received":
        journal.advance("unique", "inspection", "started")
    if phase == "completed":
        original = journal.advance("unique", "inspection", "completed")
    new = Gateway()
    new.bus = gateway.bus
    new.receive("commands/inspection", d)
    terminal = gateway.messages[-1]
    if phase == "completed":
        assert terminal == original
    else:
        assert terminal["status"] == "interrupted"
    assert new.active is None
    new.receive("commands/inspection", d)
    assert gateway.messages[-1] == terminal


@pytest.mark.parametrize("engine", ["sqlite", "postgres"])
def test_lost_terminal_and_api_confirmation(gateway, tmp_path, engine):
    if engine == "postgres" and not os.getenv("PM_TEST_PG"):
        pytest.skip("needs PostgreSQL")
    db = Store(os.environ["PM_TEST_PG"] if engine == "postgres" else tmp_path / "api")
    s = Service(db)
    g = gateway
    s.bus = g.bus
    s.receive("state", dict(mode="simulation", status="idle", time=now()))
    i = s.request("normal")[0]["inspection_id"]
    d = g.messages[-1]
    g.journal.reserve(d)
    g.journal.advance(i, "inspection", "started")
    result = g.journal.advance(i, "inspection", "blocked")
    new = Gateway()
    new.bus = g.bus
    query(new, "update lifecycle set last_sent=0")
    new.replay()
    assert g.messages[-1] == result
    s.receive("results/inspection", result)
    assert db.commands(i)[0]["gateway_result"] == result
    assert db.rows("inspections", i)[0]["status"] == "blocked"
    confirmation = g.messages[-1]
    # Lose confirmation, restart API and replay the same result.
    recovered = Service(db)
    recovered.bus = g.bus
    recovered.receive("results/inspection", result)
    assert g.messages[-1] == confirmation
    with pytest.raises(ValueError):
        recovered.receive("results/inspection", dict(result, status="failed"))
    with pytest.raises(ValueError):
        new.receive("commands/confirm", dict(confirmation, outcome="stopped"))
    assert query(new, "select confirmed from lifecycle") == [(0,)]
    for _ in range(2):
        new.receive("commands/confirm", confirmation)
    query(new, "update lifecycle set last_sent=0")
    assert new.journal.pending() == []


def test_manual_ack_after_commit_and_rejection(gateway, monkeypatch):
    g = gateway
    g.emergency.set()
    acks = []
    client = SimpleNamespace(
        ack=lambda mid, qos: (
            acks.append(
                (
                    mid,
                    query(g, "select phase from lifecycle"),
                    query(g, "select count(*) from refusals"),
                )
            )
            or 0
        )
    )

    def deliver(data, mid):
        g.bus.client.on_message(
            client,
            None,
            SimpleNamespace(
                mid=mid,
                qos=1,
                retain=False,
                topic=PREFIX + "commands/inspection",
                payload=json.dumps(data),
            ),
        )

    d = cmd()
    with monkeypatch.context() as m:

        def fail(*_):
            raise sqlite3.OperationalError

        m.setattr(g.journal, "reserve", fail)
        deliver(d, 1)
        assert not acks
    deliver(d, 1)
    deliver(dict(d, scenario="load"), 2)
    assert acks == [(1, [("rejected",)], [(0,)]), (2, [("rejected",)], [(1,)])]
    assert query(g, "select reason from refusals") == [("CommandConflict",)]
    g.emergency.clear()
    monkeypatch.setattr(threading.Thread, "start", lambda t: None)
    deliver(cmd("second"), 3)
    assert ("received",) in acks[-1][1] and acks[-1][0] == 3


def test_api_restart_before_first_result(gateway, tmp_path, monkeypatch):
    db = Store(tmp_path / "api")
    s = Service(db)
    s.bus = gateway.bus
    s.receive("state", dict(mode="simulation", status="idle", time=now()))
    i = s.request("normal")[0]["inspection_id"]
    gateway.journal.reserve(gateway.messages[-1])
    gateway.journal.advance(i, "inspection", "started")
    result = gateway.journal.advance(i, "inspection", "completed")
    restarted = Service(db)
    restarted.bus = gateway.bus
    with monkeypatch.context() as m:

        def unavailable(*_):
            raise sqlite3.OperationalError()

        m.setattr(db, "store_result", unavailable)
        with pytest.raises(sqlite3.OperationalError):
            restarted.receive("results/inspection", result)
        assert not any("outcome" in msg for msg in gateway.messages)
    restarted.receive("results/inspection", result)
    assert db.rows("inspections", i)[0]["status"] == "interrupted"
    assert db.commands(i)[0]["gateway_result"] == result
    assert gateway.messages[-1]["outcome"] == "completed"


def test_stop_duplicate_cannot_cancel_new_job(gateway):
    g = gateway
    d = cmd()
    g.journal.reserve(d)
    g.active = d["inspection_id"]
    stop = dict(d, action="stop")
    g.receive("commands/stop", stop)
    result = g.messages[-1]
    assert result["phase"] == "completed" and g.stop.is_set()
    g.active = "different"
    g.stop.clear()
    g.receive("commands/stop", stop)
    assert not g.stop.is_set() and g.messages[-1] == result
    assert query(
        g, "select phase from transitions where action='stop' order by rowid"
    ) == [("received",), ("started",), ("completed",)]


def test_failed_rejection_and_qos_zero(gateway, monkeypatch):
    acks = []
    client = SimpleNamespace(ack=lambda *args: acks.append(args) or 0)
    msg = SimpleNamespace(
        topic=PREFIX + "commands/inspection", mid=7, qos=1, retain=False, payload=b"{}"
    )
    with monkeypatch.context() as m:

        def fail(*_):
            raise sqlite3.OperationalError()

        m.setattr(gateway.journal, "transaction", fail)
        gateway.bus.client.on_message(client, None, msg)
        assert not acks and gateway.bus.storage_errors == 1
    msg.qos = 0
    msg.payload = json.dumps(cmd())
    gateway.bus.client.on_message(client, None, msg)
    assert gateway.active is None and not acks
    assert query(gateway, "select count(*) from refusals") == [(1,)]


def test_safe_archive(gateway, tmp_path, monkeypatch, caplog):
    from pm_robot.adapters.journal import Journal

    j = gateway.journal
    for i in ["old", "recent", "pending"]:
        _, e = j.reserve(cmd(i), "latched")
        if i != "pending":
            j.confirm(dict(e, outcome="rejected"))
    query(
        gateway,
        "update confirmed_at set stamp=0 where token=(select token from lifecycle where id='old')",
    )
    j.reject("unknown", "bad")
    query(gateway, "update refusals set at='2000-01-01'")
    snapshot = tmp_path / "backup.db"
    with pytest.raises(ValueError):
        j.archive(snapshot, 0)
    assert j.archive(snapshot, 30) == dict(transitions=1, refusals=1)
    assert sorted(query(gateway, "select id from transitions")) == [
        ("pending",),
        ("recent",),
    ]
    with sqlite3.connect(snapshot) as db:
        assert db.execute("select count(*) from transitions").fetchone() == (3,)
    with pytest.raises(FileExistsError):
        j.archive(snapshot, 30)
    reopened = Journal(j.path)
    with pytest.raises(ValueError, match="conflict"):
        reopened.reserve(dict(cmd("old"), scenario="load"))
    query(gateway, "update lifecycle set last_sent=0")
    assert [e["inspection_id"] for e in reopened.pending()] == ["pending"]
    monkeypatch.setenv("PM_JOURNAL_WARN_MB", "999999999")
    j.check_space()
    assert "disk low" in caplog.text


def test_archive_does_not_recover_work(gateway, tmp_path):
    from pm_robot.adapters.journal import Journal

    j = gateway.journal
    j.reserve(cmd("unfinished"))
    target = tmp_path / "snapshot.db"
    with pytest.raises(RuntimeError, match="unfinished"):
        Journal(j.path, recover=False).archive(target, 30)
    assert not target.exists()
    assert query(
        gateway, "select phase,token from lifecycle where id='unfinished'"
    ) == [("received", None)]
