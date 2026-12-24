import numpy as np
import yaml
from sklearn.ensemble import IsolationForest

from pm_robot import ROOT

from .contracts import FIELDS


class Engine:
    version = "if-synthetic-1"

    def __init__(self):
        self.limits = yaml.safe_load((ROOT / "config/thresholds.yaml").read_text())
        baseline = np.random.default_rng(42).normal(
            [0.35, 0.9, 38, 0.8, 7.4], [0.05, 0.21, 1, 0.09, 0.12], (1024, 5)
        )
        self.model = IsolationForest(
            n_estimators=48, random_state=42, contamination=0.01
        ).fit(baseline)

    def __call__(self, d, prev=None):
        m = d["measurements"]
        bad = [
            k
            for k in FIELDS
            if m.get(k, {}).get("quality") != "good"
            or m[k]["value"] is None
            or m[k]["value"] < (-70 if k == "temperature" else 0)
        ]
        result = dict(
            model=self.version, state="UNKNOWN", reasons=bad, delta={}, score=None
        )
        if bad:
            return result
        values = {k: m[k]["value"] for k in FIELDS[:-1]}
        if values["vibration_peak"] < values["vibration_rms"]:
            result["reasons"] = ["peak below RMS"]
            return result
        severity = 0
        for k, v in values.items():
            old = (prev or {}).get("measurements", {}).get(k, {})
            if old.get("quality") == "good" and old["value"] is not None:
                result["delta"][k] = round(v - old["value"], 4)
            level = sum(v >= t for t in self.limits[k])
            if k == "motor_voltage":
                level = max(level, sum(v <= t for t in self.limits["min_voltage"]))
            if level:
                severity = max(severity, level)
                result["reasons"].append(f"{k} outside baseline")
        result["score"] = float(
            self.model.decision_function([list(values.values())])[0]
        )
        if result["score"] < 0:
            severity = max(severity, 1)
            result["reasons"].append("Isolation Forest outlier")
        result["state"] = ("NORMAL", "WATCH", "ALARM")[severity]
        return result
