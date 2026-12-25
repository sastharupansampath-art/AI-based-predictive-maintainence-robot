"""Evaluate a new forest against whole held-out machines or operating runs."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import GroupShuffleSplit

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
    frame = pd.read_csv(path, dtype={"machine_id": str, "run_id": str})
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
    if values.duplicated().any():
        raise ValueError("duplicate windows require review")
    group = "machine_id" if frame.machine_id.nunique() > 1 else "run_id"
    groups = frame[group].str.strip()
    y = frame.label.eq("fault").to_numpy()
    for a, b in GroupShuffleSplit(n_splits=64, test_size=0.25, random_state=42).split(
        values, groups=groups
    ):
        normal = a[~y[a]]
        if len(normal) >= 32 and len(set(y[b])) == 2:
            break
    else:
        raise ValueError("insufficient independent groups")
    model, meta = train(
        version,
        values.iloc[normal].to_numpy(dtype=float),
        str(frame.provenance.iloc[0]),
    )
    pred = model.predict(values.iloc[b].to_numpy(dtype=float)) == -1

    def names(idx):
        return sorted(groups.iloc[idx].unique().tolist())

    per = {}
    for fault in frame.fault_type.iloc[b][y[b]].unique():
        mask = ~y[b] | (frame.fault_type.iloc[b].to_numpy() == fault)
        per[str(fault)] = metrics(y[b][mask], pred[mask])
    return dict(
        model=meta,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        quality=dict(accepted=len(frame), missing=0, duplicates=0),
        group_by=group,
        training=names(normal),
        held_out=names(b),
        machines=sorted(frame.machine_id.unique()),
        load_range=[float(frame.load.min()), float(frame.load.max())],
        overall=metrics(y[b], pred),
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
