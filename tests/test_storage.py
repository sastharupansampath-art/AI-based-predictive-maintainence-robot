import os
import sqlite3
from uuid import uuid4

import numpy as np
import pytest

from pm_robot.adapters.simulation import sample
from pm_robot.adapters.sql import BASE, Store


def test_migration_and_recovery(tmp_path):
    path = tmp_path / "test"
    with sqlite3.connect(path) as conn:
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
