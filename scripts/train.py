import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from pm_robot.domain.model import FEATURES, train


def ingest(path, source):
    frame = pd.read_csv(path)
    values = frame[FEATURES].apply(pd.to_numeric, errors="raise")
    if (
        not np.isfinite(values).all().all()
        or (values.vibration_peak < values.vibration_rms).any()
        or (values < [0, 0, -70, 0, 0]).any().any()
        or (values > 10000).any().any()
    ):
        raise ValueError("invalid measurements")
    if source == "labelled":
        if not frame.label.isin(["healthy", "fault"]).all():
            raise ValueError("invalid labels")
        values = values[frame.label == "healthy"]
    elif "label" in frame:
        raise ValueError("choose labelled mode")
    return values.to_numpy(dtype=float)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    p.add_argument("--version", required=True)
    p.add_argument(
        "--source", choices=["labelled", "operational", "synthetic"], required=True
    )
    p.add_argument("--csv")
    args = p.parse_args()
    if bool(args.csv) != (args.source != "synthetic"):
        p.error("CSV required only for real data")
    model, meta = train(
        args.version, ingest(args.csv, args.source) if args.csv else None, args.source
    )
    with args.output.open("xb") as f:
        joblib.dump((model, meta), f)
    meta["sha256"] = hashlib.sha256(args.output.read_bytes()).hexdigest()
    args.output.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2))
    print(meta["sha256"])
