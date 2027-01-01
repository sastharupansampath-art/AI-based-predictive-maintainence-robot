"""Run with gateway stopped. Refuse an active journal before opening the owner."""

import argparse
import os
import sqlite3
from pathlib import Path

from pm_robot.adapters.journal import Journal

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument(
        "--days", type=int, default=int(os.getenv("PM_JOURNAL_DAYS", "30"))
    )
    args = parser.parse_args()
    path = Path(os.environ.get("PM_GATEWAY_DB", "gateway.db")).resolve()
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        if db.execute("select 1 from lifecycle where token is null").fetchone():
            raise RuntimeError("unfinished job")
    print(Journal(path).archive(args.snapshot, args.days))
