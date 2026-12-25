import hashlib
import os
from pathlib import Path
from typing import Protocol

import joblib
import numpy as np
import sklearn
import yaml
from sklearn.ensemble import IsolationForest

from pm_robot import ROOT

from .contracts import FIELDS

FEATURES = FIELDS[:-1]


class LifeEstimator(Protocol):
    def estimate(self, degradation_history: list[dict]) -> float: ...


def train(version="if-synthetic-1", baseline=None, source="synthetic"):
    cfg = yaml.safe_load((ROOT / "config/model.yaml").read_text())
    if baseline is None:
        if source != "synthetic":
            raise ValueError("baseline required")
        baseline = np.random.default_rng(cfg["seed"]).normal(
            cfg["means"], cfg["std"], (cfg["synthetic_windows"], 5)
        )
    if len(baseline) < 32 or not np.isfinite(baseline).all():
        raise ValueError("invalid baseline")
    forest = IsolationForest(
        n_estimators=cfg["trees"],
        random_state=cfg["seed"],
        contamination=cfg["contamination"],
    ).fit(baseline)
    return forest, dict(
        version=version,
        source=source,
        features=FEATURES,
        windows=len(baseline),
        sklearn=sklearn.__version__,
        config=cfg,
        means=baseline.mean(axis=0).tolist(),
        scale=baseline.std(axis=0).clip(min=1e-6).tolist(),
        dataset=hashlib.sha256(baseline.tobytes()).hexdigest(),
    )


def load():
    if not os.getenv("PM_MODEL"):
        return train()
    content = Path(os.environ["PM_MODEL"]).read_bytes()
    if hashlib.sha256(content).hexdigest() != os.environ["PM_MODEL_SHA256"]:
        raise ValueError("unexpected model")
    from io import BytesIO

    forest, meta = joblib.load(BytesIO(content))
    if meta["features"] != FEATURES or meta["sklearn"] != sklearn.__version__:
        raise ValueError("incompatible artifact")
    return forest, meta
