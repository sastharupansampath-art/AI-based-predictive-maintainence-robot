"""Evaluate the deployed Engine against whole held-out machines or operating runs."""

import argparse
import hashlib
import io
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import GroupShuffleSplit

from pm_robot.domain.assessment import Engine
from pm_robot.domain.contracts import FIELDS, packet
from pm_robot.domain.dataset import validated
from pm_robot.domain.model import train


def metrics(y, p):
    tn, fp, fn, tp = map(int, confusion_matrix(y, p, labels=[False, True]).ravel())

    def ratio(n, d):
        return n / d if d else None

    return dict(
        confusion=[[tn, fp], [fn, tp]],
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fp + fn),
        false_positive_rate=ratio(fp, tn + fp),
        false_negative_rate=ratio(fn, tp + fn),
    )


def evaluate(path, version):
    if not version.strip():
        raise ValueError("empty version")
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
    invalid = (~frame[qualities].eq("good").all(axis=1) | (distance < 0)).to_numpy()
    if values.duplicated().any():
        raise ValueError("duplicate windows require review")
    group = "machine_id" if frame.machine_id.nunique() > 1 else "run_id"
    groups = frame[group].str.strip()
    y = frame.label.eq("fault").to_numpy()
    for a, b in GroupShuffleSplit(n_splits=64, test_size=0.25, random_state=42).split(
        values, groups=groups
    ):
        normal = a[~y[a] & ~invalid[a]]
        if len(normal) >= 32 and len(set(y[b])) == 2:
            break
    else:
        raise ValueError("insufficient independent groups")
    model, meta = train(
        version,
        values.iloc[normal].to_numpy(dtype=float),
        "labelled" if collected else "synthetic",
    )
    engine = Engine((model, meta))
    if collected:
        c = engine.calibration
        if c["status"] == "verified" and not all(
            frame.loc[normal, k].eq(value).all()
            for k, value in dict(
                board_id=c["board_id"],
                firmware=c["firmware"],
                record=engine.digest,
                calibration="verified",
            ).items()
        ):
            raise ValueError("unverified training acquisition")
    stream = io.BytesIO()
    joblib.dump((model, meta), stream)
    outcomes = []
    for idx in b:
        row = frame.iloc[idx]
        d = packet(
            "evaluation", 0, [*values.iloc[idx].tolist(), float(distance.iloc[idx])]
        )
        d["source_mode"] = "hardware" if collected else "simulation"
        if collected:
            d["diagnostics"] = {k: row[k] for k in diagnostics}
        for k, q in zip(FIELDS, qualities, strict=True):
            d["measurements"][k]["quality"] = row[q]
        result = engine(d)
        outcomes.append(
            dict(
                row=int(idx) + 2,
                machine=row.machine_id,
                run=row.run_id,
                load=float(row.load),
                fault_type=row.fault_type,
                label=row.label,
                state=result["state"],
                reasons=result["reasons"],
                triggers=result["triggers"],
            )
        )
    states = np.array([r["state"] for r in outcomes])
    decided = states != "UNKNOWN"
    pred = np.isin(states, ["WATCH", "ALARM"])

    def summary(mask):
        scored = mask & decided
        bad = invalid[b] & mask
        return dict(
            **metrics(y[b][scored], pred[scored]),
            counts={
                k: int(sum(mask & (states == k)))
                for k in ("HEALTHY", "WATCH", "ALARM", "UNKNOWN")
            },
            unknown_rate=float(np.mean(~decided[mask])),
            invalid_count=int(bad.sum()),
            invalid_rejection_rate=float(np.mean(~decided[bad])) if bad.any() else None,
        )

    def names(idx):
        return sorted(groups.iloc[idx].unique().tolist())

    per = {}
    for fault in frame.fault_type.iloc[b][y[b]].unique():
        mask = ~y[b] | (frame.fault_type.iloc[b].to_numpy() == fault)
        per[str(fault)] = summary(mask)
    return dict(
        model=meta,
        model_sha256=hashlib.sha256(stream.getvalue()).hexdigest(),
        thresholds=engine.limits,
        calibration_sha256=engine.digest if collected else None,
        provenance=frame.provenance.iloc[0],
        outcomes=outcomes,
        per_load={
            str(load): summary(frame.load.iloc[b].to_numpy() == load)
            for load in sorted(frame.load.iloc[b].unique())
        },
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        quality=dict(accepted=len(frame), invalid=int(invalid.sum()), duplicates=0),
        group_by=group,
        training=names(normal),
        held_out=names(b),
        machines=sorted(frame.machine_id.unique()),
        load_range=[float(frame.load.min()), float(frame.load.max())],
        overall=summary(np.ones(len(b), dtype=bool)),
        per_fault=per,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("csv", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("--version", required=True)
    args = p.parse_args()
    result = evaluate(args.csv, args.version)
    with args.report.open("x") as output:
        json.dump(result, output, indent=2, allow_nan=False)
