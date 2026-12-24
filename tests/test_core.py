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
