import numpy as np
import yaml

from pm_robot import ROOT

from .calibration import record
from .contracts import FIELDS
from .model import load


class Engine:
    version = "if-synthetic-1"

    def __init__(self, artifact=None):
        self.calibration, self.digest = record()
        self.limits = yaml.safe_load((ROOT / "config/thresholds.yaml").read_text())
        self.model, self.metadata = artifact if artifact is not None else load()
        self.version = self.metadata["version"]

    def _model_binding(self):
        return self.calibration["model"] == self.version

    def __call__(self, d, prev=None):
        m = d["measurements"]
        bad = [
            k
            for k in FIELDS
            if m.get(k, {}).get("quality") != "good"
            or m[k].get("value") is None
            or not np.isfinite(m[k]["value"])
            or m[k]["value"] < (-70 if k == "temperature" else 0)
        ]
        result = dict(
            model=self.version,
            baseline=self.metadata["source"],
            quality=round(1 - len(bad) / len(FIELDS), 3),
            state="UNKNOWN",
            reasons=bad,
            delta={},
            score=None,
            triggers=[],
        )
        if d.get("source_mode") == "hardware":
            diag = d.get("diagnostics", {})
            c = self.calibration
            if not (
                c["status"] == "verified"
                and diag.get("record") == self.digest
                and diag.get("calibration") == "verified"
                and diag.get("board_id") == c["board_id"]
                and diag.get("firmware") == c["firmware"]
                and self._model_binding()
                and self.metadata["source"] == "labelled"
            ):
                result["reasons"].append("hardware calibration or model unverified")
                return result
        if bad:
            return result
        values = {k: m[k]["value"] for k in FIELDS[:-1]}
        if values["vibration_peak"] < values["vibration_rms"]:
            result["quality"] = 0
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
                result["triggers"].append("threshold:" + k)
                severity = max(severity, level)
                result["reasons"].append(
                    f"{k}={v:.3g} crossed {self.limits['min_voltage' if k == 'motor_voltage' and v <= self.limits['min_voltage'][0] else k][level - 1]}"
                )
        result["score"] = float(
            self.model.decision_function([list(values.values())])[0]
        )
        if result["score"] < 0:
            result["triggers"].append("forest")
            severity = max(severity, 1)
            z = abs(
                (np.array(list(values.values())) - self.metadata["means"])
                / self.metadata["scale"]
            )
            k = list(values)[int(z.argmax())]
            result["reasons"].append(
                f"Isolation Forest outlier, largest standardized deviation {k}={values[k]:.3g}"
            )
        result["state"] = ("HEALTHY", "WATCH", "ALARM")[severity]
        return result
