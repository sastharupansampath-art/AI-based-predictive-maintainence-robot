import hashlib

import joblib
import numpy as np
import pytest

from pm_robot.domain.model import FEATURES, load, train
from scripts.train import ingest


def test_artifact(tmp_path, monkeypatch):
    path = tmp_path / "model"
    forest, meta = train()
    joblib.dump((forest, meta), path)
    monkeypatch.setenv("PM_MODEL", str(path))
    monkeypatch.setenv("PM_MODEL_SHA256", "wrong")
    with pytest.raises(ValueError):
        load()
    monkeypatch.setenv("PM_MODEL_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    other, info = load()
    assert info == meta and np.allclose(
        other.decision_function([meta["means"]]),
        forest.decision_function([meta["means"]]),
    )


def test_ingest(tmp_path):
    path = tmp_path / "readings.csv"
    path.write_text(
        ",".join(FEATURES) + ",label\n1,2,30,1,7,healthy\n6,9,90,3,7,fault\n"
    )
    assert len(ingest(path, "labelled")) == 1
    with pytest.raises(ValueError):
        ingest(path, "operational")
