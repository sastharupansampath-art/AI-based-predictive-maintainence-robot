"""Run offline without triggering gateway restart recovery."""

import argparse
import os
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
    print(Journal(path, recover=False).archive(args.snapshot, args.days))
