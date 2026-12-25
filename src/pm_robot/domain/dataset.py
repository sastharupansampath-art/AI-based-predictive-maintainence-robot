import numpy as np
import pandas as pd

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
