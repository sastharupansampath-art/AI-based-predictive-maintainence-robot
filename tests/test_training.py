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


@pytest.mark.parametrize(
    "gate",
    ["uncalibrated", "board_id", "firmware", "record", "synthetic", "quality", "valid"],
)
def test_hardware_eligibility(gate):
    from pm_robot.domain.assessment import Engine
    from pm_robot.domain.contracts import packet

    engine = Engine()
    engine.calibration = dict(
        status="verified", board_id="fixture", firmware="test", model=engine.version
    )
    engine.metadata["source"] = "labelled"
    d = packet("gate", 0, [*engine.metadata["means"], 1])
    d.update(
        source_mode="hardware",
        diagnostics=dict(
            board_id="fixture",
            firmware="test",
            calibration="verified",
            record=engine.digest,
        ),
    )
    if gate == "uncalibrated":
        engine.calibration["status"] = "uncalibrated"
    elif gate == "synthetic":
        engine.metadata["source"] = "synthetic"
    elif gate == "quality":
        d["measurements"]["temperature"]["quality"] = "invalid"
    elif gate != "valid":
        d["diagnostics"][gate] = "mismatch"
    result = engine(d)
    assert result["state"] == ("HEALTHY" if gate == "valid" else "UNKNOWN")


def test_engine_report(tmp_path):
    import json

    import pandas as pd

    from scripts.evaluate import evaluate

    i = np.arange(160)
    values = np.random.default_rng(42).normal(
        [0.35, 0.9, 38, 0.8, 7.4], [0.05, 0.08, 1, 0.09, 0.12], (160, 5)
    )
    values[i % 4 == 0, 2:] = [80, 4, 11]
    f = pd.DataFrame(values, columns=FEATURES)
    f["machine_id"] = i // 40
    f["run_id"] = i // 20
    f["load"] = i % 2
    f["label"] = np.where(i % 4, "healthy", "fault")
    f["fault_type"] = np.where(i % 4, "none", "heat")
    f["provenance"] = "synthetic"
    f["temperature_quality"] = np.where(i % 10, "good", "invalid")
    path = tmp_path / "samples.csv"
    f.to_csv(path, index=False)
    report = evaluate(path, "test")
    assert report == evaluate(path, "test")
    json.dumps(report, allow_nan=False)
    assert report["group_by"] == "machine_id"
    assert set(report["training"]).isdisjoint(report["held_out"])
    assert report["overall"]["invalid_rejection_rate"] == 1
    assert report["overall"]["counts"]["UNKNOWN"] == 4
    assert report["overall"]["counts"]["ALARM"] == 8
    assert any(
        "threshold:temperature" in r["triggers"] and "forest" in r["triggers"]
        for r in report["outcomes"]
    )
    for key, value in [
        ("fault_type", "none"),
        ("provenance", "collected"),
        ("load", "NaN"),
    ]:
        broken = f.copy()
        broken.loc[0, key] = value if key != "load" else np.nan
        broken.to_csv(path, index=False)
        with pytest.raises(ValueError):
            evaluate(path, "bad")
    f["acquisition_id"] = "shared"
    f.to_csv(path, index=False)
    with pytest.raises(ValueError):
        evaluate(path, "overlap")
