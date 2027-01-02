import numpy as np
import pandas as pd

from .calibration import record
from .contracts import FIELDS
from .model import FEATURES


def validated(frame):
    if not set(FEATURES) <= set(frame.columns):
        raise ValueError("missing features")
    values = frame[FEATURES].apply(pd.to_numeric, errors="raise")
    if (
        not np.isfinite(values).all().all()
        or (values.vibration_peak < values.vibration_rms).any()
        or (values < [0, 0, -70, 0, 0]).any().any()
        or (values > 10000).any().any()
    ):
        raise ValueError("invalid measurements")
    return values


def collected_inputs(frame, values, distance):
    calibration, digest = record()
    if calibration["status"] != "verified":
        raise ValueError("unverified calibration")
    expected = dict(
        board_id=calibration["board_id"],
        firmware=calibration["firmware"],
        record=digest,
        calibration="verified",
    )
    for k, channel in calibration["channels"].items():
        if k not in FIELDS:
            continue
        expected[k + "_sensor_id"] = channel["sensor_id"]
        measured = distance if k == "obstacle_distance" else values[k]
        outside = ~measured.between(channel["min"], channel["max"])
        frame.loc[outside, k + "_quality"] = "invalid"
    for k, value in expected.items():
        if k not in frame or not frame[k].eq(value).all():
            raise ValueError("invalid acquisition " + k)
    return digest


def read_windows(path):
    frame = pd.read_csv(path, dtype=str)
    if frame.empty:
        raise ValueError("empty dataset")
    values = validated(frame)
    for k in ["machine_id", "run_id", "provenance", "fault_type", "load", "label"]:
        if (
            k not in frame
            or frame[k].isna().any()
            or frame[k].astype(str).str.strip().eq("").any()
        ):
            raise ValueError("missing " + k)
    if (
        not frame.label.isin(["healthy", "fault"]).all()
        or not frame.provenance.isin(["synthetic", "collected"]).all()
        or frame.provenance.nunique() != 1
    ):
        raise ValueError("labels or mixed provenance")
    if not np.isfinite(pd.to_numeric(frame.load)).all():
        raise ValueError("invalid load")
    frame["load"] = pd.to_numeric(frame.load)
    for k in ("machine_id", "run_id", "fault_type"):
        if not frame[k].eq(frame[k].str.strip()).all():
            raise ValueError("ambiguous identifiers")
    if not frame.label.eq("healthy").equals(frame.fault_type.eq("none")):
        raise ValueError("inconsistent labels")
    if "acquisition_id" in frame:
        acq = frame.acquisition_id.str.strip()
        if (
            acq.isna().any()
            or acq.eq("").any()
            or (frame.groupby(acq)[["machine_id", "run_id"]].nunique() > 1).any().any()
        ):
            raise ValueError("split acquisition")
    collected = frame.provenance.iloc[0] == "collected"
    diagnostics = ["board_id", "firmware", "record", "calibration"]
    qualities = [k + "_quality" for k in FIELDS]
    if collected:
        for k in diagnostics + qualities + ["obstacle_distance"]:
            if (
                k not in frame
                or frame[k].isna().any()
                or frame[k].str.strip().eq("").any()
            ):
                raise ValueError("missing " + k)
    if "obstacle_distance" not in frame:
        frame["obstacle_distance"] = 1.0
    distance = pd.to_numeric(frame.obstacle_distance)
    if not np.isfinite(distance).all():
        raise ValueError("invalid distance")
    for k in qualities:
        if k not in frame:
            frame[k] = "good"
        if not frame[k].isin(["good", "invalid", "missing"]).all():
            raise ValueError("bad quality")
    digest = collected_inputs(frame, values, distance) if collected else None
    invalid = (~frame[qualities].eq("good").all(axis=1) | (distance < 0)).to_numpy()
    if values.duplicated().any():
        raise ValueError("duplicate windows require review")
    return frame, values, distance, invalid, digest
