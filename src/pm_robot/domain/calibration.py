import hashlib
import json
import math
import os
from datetime import date
from pathlib import Path

from pm_robot import ROOT

from .contracts import FIELDS


def record():
    raw = Path(
        os.getenv("PM_CALIBRATION", ROOT / "config/calibration.json")
    ).read_bytes()
    config = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    if config["status"] == "verified":
        if date.fromisoformat(config["date"]) > date.today():
            raise ValueError("future calibration")
        for k in ("board_id", "firmware", "model", "method", "instrument", "reviewer"):
            if not isinstance(config.get(k), str) or not config[k].strip():
                raise ValueError("missing " + k)
        for name in FIELDS:
            c = config["channels"][name]
            if (
                not isinstance(c.get("sensor_id"), str)
                or not c["sensor_id"].strip()
                or not all(
                    math.isfinite(c[k]) for k in ("gain", "offset", "min", "max")
                )
                or c["gain"] <= 0
                or c["min"] >= c["max"]
            ):
                raise ValueError("invalid calibration")
    elif config["status"] != "uncalibrated":
        raise ValueError("unsupported calibration status")
    return config, digest


def apply(packet, config, digest):
    diag = packet["diagnostics"]
    diag["calibration"] = "uncalibrated"
    diag["record"] = digest
    if (
        config["status"] != "verified"
        or diag.get("firmware") != config["firmware"]
        or config["board_id"] != os.getenv("PM_BOARD_ID")
    ):
        return
    diag.update(calibration="verified", board_id=config["board_id"])
    diag["raw"] = [packet["measurements"][k]["value"] for k in FIELDS]
    for k in FIELDS:
        m = packet["measurements"][k]
        c = config["channels"][k]
        if m["quality"] != "good":
            continue
        value = m["value"] * c["gain"] + c["offset"]
        if not c["min"] <= value <= c["max"]:
            m.update(value=None, quality="invalid")
        else:
            m["value"] = value
