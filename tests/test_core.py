import numpy as np
import pytest

from pm_robot.adapters.simulation import Rover, sample
from pm_robot.adapters.sql import Store


def test_order(tmp_path):
    db = Store(tmp_path / "db")
    db.start("a", "normal")
    p = sample("a", 1, "normal", np.random.default_rng())

    def ok(*args):
        return {"state": "NORMAL"}

    db.save(p, ok)
    for bad in [
        p,
        dict(p, sequence_number=0),
        dict(p, event_time_utc="2020-01-01T00:00:00Z"),
        dict(p, source_mode="hardware"),
    ]:
        with pytest.raises(ValueError):
            db.save(bad, ok)
    assert len(db.rows("telemetry")) == 1


def test_rover():
    r = Rover()
    assert r.step(1, 1, 1, 1) == 1
    assert r.step(-1, -1, 1, 1) == 0
    r.step(-1, 1, 1, 1)
    assert r.yaw > 0
    r.step(1, 1, 1, 0.1)
    assert not any(r.wheels)


def test_quality_and_trend(tmp_path):
    from pm_robot.domain.assessment import Engine

    engine = Engine()
    rng = np.random.default_rng(3)
    first = sample("a", 0, "normal", rng)
    second = sample("a", 1, "normal", rng)
    second["measurements"]["temperature"]["value"] = 57
    a = engine(second, first)
    assert a["state"] == "WATCH" and a["delta"]["temperature"] > 0
    del second["measurements"]["vibration_peak"]
    assert engine(second)["state"] == "UNKNOWN"
    db = Store(tmp_path / "db")
    db.start("a", "normal")
    first["measurements"]["temperature"]["value"] = float("nan")
    with pytest.raises(ValueError):
        db.save(first, engine)
    assert db.rows("telemetry") == []


def test_concurrent_start_and_duplicate_id(tmp_path):
    import sqlite3

    db = Store(tmp_path / "db")
    db.start("a", "normal")
    with pytest.raises(sqlite3.IntegrityError):
        db.start("b", "normal")

    def ok(*args):
        return {"state": "NORMAL"}

    d = sample("a", 0, "normal", np.random.default_rng(3))
    db.save(d, ok)
    with pytest.raises(sqlite3.IntegrityError):
        db.save(dict(d, sequence_number=1), ok)
    db.finish("a", "completed")
    with pytest.raises(ValueError):
        db.save(dict(d, sequence_number=2), ok)
    assert len(db.rows("telemetry")) == 1
