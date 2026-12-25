from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix, precision_score, recall_score

from pm_robot.adapters.simulation import sample
from pm_robot.adapters.sql import Store
from pm_robot.domain.assessment import Engine

engine = Engine()
rng = np.random.default_rng(897)
rows = []
with TemporaryDirectory() as tmp:
    db = Store(tmp + "/sample.db")
    db.start("bench", "normal")
    for n, fault in enumerate(
        ["normal"] * 300 + ["vibration", "overheating", "load"] * 100
    ):
        d = sample("bench", n, fault, rng)
        d["sequence_number"] = n % 100
        if n and not n % 100:
            db.finish("bench", "completed")
            db = Store(tmp + f"/sample{n}.db")
            db.start("bench", "normal")
        t = perf_counter()
        a = engine(d)
        latency = perf_counter() - t
        t = perf_counter()
        db.save(d, engine)
        rows.append(
            [
                fault != "normal",
                a["score"] < 0,
                a["state"] != "HEALTHY",
                latency * 1000,
                (perf_counter() - t) * 1000,
            ]
        )
df = pd.DataFrame(rows, columns=["fault", "forest", "combined", "infer", "save"])
print(
    "# Synthetic benchmark\n\nSeed 897. 300 normal windows and 100 each vibration, heat and load. No real machine data. Columns below use [TN, FP, FN, TP]."
)
for target in ["forest", "combined"]:
    y, p = df.fault, df[target]
    tn, fp, fn, tp = confusion_matrix(y, p).ravel()
    print(
        f"\n- {target} [{tn}, {fp}, {fn}, {tp}], precision {precision_score(y, p):.4f}, recall {recall_score(y, p):.4f}, false-positive rate {fp / (tn + fp):.4f}"
    )
print(
    f"\nLocal p95 inference {df.infer.quantile(0.95):.2f} ms. Validation, assessment and SQLite commit together p95 {df.save.quantile(0.95):.2f} ms. Excludes network and browser."
)
