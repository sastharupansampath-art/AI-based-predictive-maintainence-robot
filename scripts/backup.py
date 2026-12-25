"""Consistent SQLite snapshot or restore to a new file only."""

import argparse
import os
import sqlite3
from pathlib import Path


def snapshot(source: Path, target: Path):
    if not source.is_file():
        raise FileNotFoundError(source)
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    from contextlib import closing

    with (
        closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as src,
        closing(sqlite3.connect(target)) as dest,
    ):
        src.backup(dest)
        if (
            dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or dest.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise RuntimeError("invalid snapshot")
        return dest.execute("select count(*) from inspections").fetchone()[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    print("Verified inspections", snapshot(args.source, args.target))
