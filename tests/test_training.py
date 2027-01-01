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


def test_collected_candidate_independent_of_deployment(tmp_path, monkeypatch):
    """All inputs are generated fixtures for the collected-data code path."""
    import json

    import pandas as pd

    from pm_robot.domain.assessment import Engine
    from pm_robot.domain.contracts import FIELDS, packet
    from scripts.evaluate import evaluate

    path = tmp_path / "calibration.json"
    config = dict(
        status="verified",
        board_id="fixture",
        firmware="fixture-fw",
        model="v1",
        date="2020-01-01",
        method="fixture",
        instrument="fixture",
        reviewer="fixture",
        channels={
            k: dict(sensor_id="fixture-" + k, gain=1, offset=0, min=0, max=100)
            for k in FIELDS
        },
    )
    raw = json.dumps(config).encode()
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    monkeypatch.setenv("PM_CALIBRATION", str(path))
    i = np.arange(160)
    f = pd.DataFrame(
        np.random.default_rng(7).normal(
            [0.35, 0.9, 38, 0.8, 7.4], [0.01, 0.02, 1, 0.09, 0.1], (160, 5)
        ),
        columns=FEATURES,
    )
    f.loc[i % 4 == 0, "temperature"] = 80
    diag = dict(
        board_id="fixture", firmware="fixture-fw", record=digest, calibration="verified"
    )
    f = f.assign(
        **diag,
        machine_id="fixture",
        run_id=i // 40,
        load=1,
        label=np.where(i % 4, "healthy", "fault"),
        fault_type=np.where(i % 4, "none", "heat"),
        provenance="collected",
        obstacle_distance=1,
    )
    for k in FIELDS:
        f[k + "_sensor_id"] = "fixture-" + k
        f[k + "_quality"] = "good"
    f.loc[i % 10 == 0, "temperature_quality"] = "invalid"
    csv = tmp_path / "input.csv"
    f.to_csv(csv, index=False)
    r = evaluate(csv, "v2")
    m = r["overall"]
    assert r["acquisition_model"] == "v1" and r["model"]["version"] == "v2"
    assert r["calibration_sha256"] == digest and not r["deployment_approved"]
    assert (m["eligible"], m["decided"], m["abstained"]) == (40, 36, 4)
    assert m["coverage"] == 0.9 and m["accuracy_on_decided"] == m["correct"] / 36
    assert m["coverage_adjusted_accuracy"] == m["correct"] / 40
    assert r["per_class"]["fault"]["eligible"] == 10
    assert r["per_class"]["healthy"]["eligible"] == 30
    tn_fp, fn_tp = m["confusion"]
    assert r["per_class"]["healthy"]["confusion"] == [fn_tp[::-1], tn_fp[::-1]]
    assert r["per_class"]["fault"]["confusion"] == m["confusion"]
    assert sum(x["predicted_positive"] for x in r["per_class"].values()) == 36
    assert path.read_bytes() == raw
    hardware = packet("test", 0, [0.35, 0.9, 38, 0.8, 7.4, 1])
    hardware.update(source_mode="hardware", diagnostics=diag)
    model, meta = train("v2", f.loc[i % 4 != 0, FEATURES].to_numpy(), "labelled")
    assert Engine((model, meta))(hardware)["state"] == "UNKNOWN"
    assert Engine((model, dict(meta, version="v1")))(hardware)["state"] != "UNKNOWN"
    for k in [*diag, "temperature_sensor_id"]:
        broken = f.copy()
        broken.loc[0, k] = "mismatch"
        broken.to_csv(csv, index=False)
        with pytest.raises(ValueError, match="invalid acquisition"):
            evaluate(csv, "v2")
    f.loc[i // 40 == int(r["held_out"][0]), "temperature_quality"] = "invalid"
    f.to_csv(csv, index=False)
    m = evaluate(csv, "v2")["overall"]
    assert (
        m["coverage"] == 0
        and m["accuracy_on_decided"] is None
        and m["coverage_adjusted_accuracy"] == 0
    )
    assert path.read_bytes() == raw
    monkeypatch.delenv("PM_CALIBRATION")
    with pytest.raises(ValueError, match="unverified calibration"):
        evaluate(csv, "v2")
