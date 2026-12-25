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


def test_groups(tmp_path):
    import pandas as pd

    from scripts.evaluate import evaluate

    f = pd.DataFrame(
        [[0.1 + i * 0.001, 1, 32, 1, 7] for i in range(160)], columns=FEATURES
    )
    f["machine_id"] = "fixture"
    f["run_id"] = np.arange(160) // 40
    f["load"] = 1
    f["label"] = np.where(np.arange(160) % 4, "healthy", "fault")
    f["fault_type"] = np.where(f.label == "healthy", "none", "load")
    f["provenance"] = "synthetic"
    path = tmp_path / "test.csv"
    f.to_csv(path, index=False)
    r = evaluate(path, "test")
    assert not set(r["training"]) & set(r["held_out"])
    assert r["model"]["windows"] == 90 and "load" in r["per_fault"]
    f.loc[1] = f.loc[0]
    f.to_csv(path, index=False)
    with pytest.raises(ValueError):
        evaluate(path, "test")


def test_unverified():
    from pm_robot.adapters.simulation import sample
    from pm_robot.domain.assessment import Engine

    d = sample("test", 0, "normal", np.random.default_rng(4))
    d["source_mode"] = "hardware"
    assert Engine()(d)["state"] == "UNKNOWN"


def test_review(monkeypatch):
    from pm_robot.domain.calibration import apply
    from pm_robot.domain.contracts import FIELDS, packet
    from scripts.calibrate import inspect

    d = packet("t", 0, [1, 2, 30, 1, 7, 0.5])
    d["diagnostics"] = {"samples": 24, "span_us": 46000, "firmware": "fixture"}
    report = inspect(d, {"temperature": 29})
    assert report["hz"] == 500 and report["channels"]["temperature"]["difference"] == 1
    monkeypatch.setenv("PM_BOARD_ID", "fixture")
    config = dict(
        board_id="fixture",
        status="verified",
        firmware="fixture",
        channels={k: dict(gain=1, offset=0, min=0, max=10) for k in FIELDS},
    )
    apply(d, config, "0" * 64)
    assert d["measurements"]["temperature"]["quality"] == "invalid"
