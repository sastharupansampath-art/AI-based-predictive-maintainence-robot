import os
import sqlite3
from contextlib import closing
from uuid import uuid4

import numpy as np
import pytest

from pm_robot.adapters.simulation import sample
from pm_robot.adapters.sql import BASE, Store


def test_migration_and_recovery(tmp_path):
    path = tmp_path / "test"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(BASE + "PRAGMA user_version=1;")
    db = Store(path)
    db.record("viewer", "read", 200)
    path.rename(tmp_path / "saved")
    db.path = tmp_path / "absent" / "db"
    assert not db.ready()
    db.path = tmp_path / "saved"
    assert db.ready()


@pytest.mark.skipif(not os.getenv("PM_TEST_PG"), reason="isolated PostgreSQL required")
def test_pg():
    d = Store(os.environ["PM_TEST_PG"])
    i = uuid4().hex
    d.start(i, "load")
    try:
        d.save(
            sample(i, 0, "load", np.random.default_rng()),
            lambda *args: dict(state="ALARM", reasons=["load"]),
        )
        assert d.rows("telemetry", i)[0]["sequence_number"] == 0
        assert d.acknowledge(d.rows("alerts", i)[0]["message_id"])
    finally:
        d.finish(i, "completed")
    assert Store(d.path).rows("inspections", i)[0]["status"] == "completed"


def test_retention(tmp_path):
    db = Store(tmp_path / "db")
    db.start("old", "normal")
    db.save(
        sample("old", 0, "load", np.random.default_rng()),
        lambda *a: {"state": "ALARM", "reasons": ["load"]},
    )
    db.finish("old", "completed")
    db.start("active", "normal")
    with db.connect() as conn:
        conn.execute(
            "update inspections set ended='2020-01-01' where inspection_id='old'"
        )
    db.prune(30)
    assert db.rows("alerts") == db.rows("telemetry") == []
    assert db.rows("inspections")[0]["inspection_id"] == "active"


def test_backup(tmp_path):
    from scripts.backup import snapshot

    path = tmp_path / "db"
    dst = tmp_path / "recovered"
    db = Store(path)
    db.start("test", "normal")
    db.finish("test", "completed")
    assert snapshot(path, dst) == 1
    assert Store(dst).rows("inspections") == db.rows("inspections")
    with pytest.raises(FileExistsError):
        snapshot(path, dst)


@pytest.mark.parametrize("engine", ["sqlite", "postgres"])
def test_once_recovery(engine, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    if engine == "postgres" and not os.getenv("PM_TEST_PG"):
        pytest.skip("requires postgres")
    path = os.environ["PM_TEST_PG"] if engine == "postgres" else tmp_path / "db"
    db = Store(path)
    key = uuid4().hex
    started, release = Event(), Event()
    calls = []

    def operation(i, lease):
        started.set()
        assert release.wait(5)
        calls.append(i)
        db.start(i, "normal", lease)
        db.finish(i, "completed")
        return {"inspection_id": i}, 202

    with ThreadPoolExecutor(4) as pool:
        f = pool.submit(db.once, key, "a", operation)
        assert started.wait(5)
        assert (
            list(pool.map(lambda _: db.once(key, "a", operation)[1], range(3)))
            == [409] * 3
        )
        release.set()
        expected = f.result()
    assert db.once(key, "a", operation) == expected
    assert db.once(key, "b", operation)[1] == 409
    assert len(calls) == 1
    for created in (False, True):
        key = uuid4().hex

        def crash(i, lease):
            if created:
                operation(i, lease)
            raise sqlite3.OperationalError("interrupted")

        before = len(calls)
        with pytest.raises(sqlite3.OperationalError):
            db.once(key, "x", crash)
        assert db.once(key, "x", operation)[1] == 409
        with db.connect() as c:
            c.execute(
                "update requests set created='2020-01-01T00:00:00+00:00' where key=?",
                (key,),
            )
        assert Store(path).once(key, "x", operation) == (
            {"inspection_id": calls[-1]},
            202,
        )
        assert len(calls) == before + 1
    key = uuid4().hex
    assert db.once(key, "x", lambda *_: ({"error": "failed"}, 503)) == db.once(
        key, "x", operation
    )
    with pytest.raises(RuntimeError):
        with db.connect() as c:
            c.execute("delete from requests where key=?", (key,))
            raise RuntimeError
    assert db.once(key, "x", operation)[1] == 503
