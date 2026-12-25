"""Inspect an exported report or raw packet and write a private review file."""

import argparse
import json
import math
from pathlib import Path

from pm_robot import ROOT
from pm_robot.domain.contracts import FIELDS, telemetry


def inspect(d, refs):
    a = d.get("assessment", {})
    telemetry.validate({k: v for k, v in d.items() if k != "assessment"})
    diag = d.get("diagnostics", {})
    n = diag.get("samples", 0)
    span = diag.get("span_us", 0)
    out = dict(
        mode=d["source_mode"],
        message=d["message_id"],
        firmware=diag.get("firmware"),
        model=a.get("model"),
        hz=(n - 1) * 1e6 / span if span and n > 1 else None,
        jitter_us=diag.get("jitter_us"),
        ms=d["sample_window_ms"],
        channels={},
    )
    for i, k in enumerate(FIELDS):
        m = d["measurements"].get(k, {})
        raw = diag["raw"][i] if "raw" in diag else m.get("value")
        ref = refs.get(k)
        if ref is not None and not math.isfinite(ref):
            raise ValueError("invalid reference")
        out["channels"][k] = dict(
            raw=raw,
            quality=m.get("quality", "missing"),
            reference=ref,
            difference=raw - ref if raw is not None and ref is not None else None,
        )
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--references", type=Path)
    args = p.parse_args()
    data = json.loads(args.input.read_text())
    references = json.loads(args.references.read_text()) if args.references else {}
    review = json.loads((ROOT / "config/calibration.json").read_text())
    review["observations"] = [
        inspect(d, references.get(d["message_id"], {}))
        for d in data.get("readings", [data])
    ]
    with args.output.open("x") as f:
        json.dump(review, f, indent=2, allow_nan=False)
