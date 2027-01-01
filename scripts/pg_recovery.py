"""Offline drill using only a new Unix-socket cluster and disposable broker."""

import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg
from check_redelivery import broker

from pm_robot import ROOT

sys.path.insert(0, str(ROOT))
from apps.api import create_app  # noqa: E402


@contextmanager
def cluster(root):
    data = root / "pg"
    subprocess.run(
        ["initdb", "-U", "robot", "-A", "trust", "-D", data],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    ctl = ["pg_ctl", "-D", data, "-l", root / "postgres.log"]
    subprocess.run(
        [*ctl, "-o", f"-k {root} -h ''", "start"], check=True, stdout=subprocess.DEVNULL
    )
    try:
        for name in ("source_lab", "recovered_lab"):
            subprocess.run(["createdb", "-h", root, "-U", "robot", name], check=True)
        yield
    finally:
        subprocess.run([*ctl, "stop"], check=True, stdout=subprocess.DEVNULL)


def exercise(root, name, expected=None):
    os.environ["PM_DB"] = f"postgresql://robot@/{name}?host={root}"
    app = create_app()
    s = app.extensions["inspection"]
    client = app.test_client()
    auth = ("operator", os.environ["PM_OPERATOR"])
    try:
        for _ in range(100):
            if client.get("/api/v1/ready", auth=auth).status_code == 200:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("restored service unavailable")
        response = client.post(
            "/api/v1/inspections",
            auth=auth,
            json={"scenario": "overheating"},
            headers={"X-PM": "1", "Idempotency-Key": "restore-test"},
        )
        assert response.status_code == 202
        i = response.json["inspection_id"]
        if expected:
            assert i == expected and not s.active and s.bus.attempts == 0
        for _ in range(300):
            if not s.active:
                break
            time.sleep(0.1)
        r = client.get("/api/v1/reports/" + i, auth=auth).json
        assert (
            r["inspection"]["status"] == "completed"
            and len(r["readings"]) == 100
            and r["alerts"]
        )
        assert r["delivery"][0]["gateway_result"]["status"] == "completed"
        return i
    finally:
        s.shutdown.set()
        s.worker.join(5)
        assert not s.worker.is_alive()
        s.bus.client.disconnect()
        s.bus.client.loop_stop()


def snapshot(root, name):
    with psycopg.connect(host=str(root), dbname=name, user="robot") as db:
        assert db.execute(
            "select version from migrations order by version"
        ).fetchall() == [(1,), (2,), (3,)]
        assert db.execute(
            "select count(*) from pg_constraint where contype='f' and not convalidated"
        ).fetchone() == (0,)
        result = {}
        for table in (
            "inspections",
            "telemetry",
            "alerts",
            "outbox",
            "requests",
            "gateway_results",
            "audit",
            "rejected",
        ):
            result[table] = db.execute(
                f"select row_to_json(t)::text from {table} t order by 1"
            ).fetchall()
        assert all(result[k] for k in result if k != "rejected")
        return result


def drill():
    if not __debug__ or os.getenv("PM_MODE", "simulation") != "simulation":
        raise RuntimeError("assertions required")
    for key in list(os.environ):
        if key.startswith(("PG", "PM_")):
            del os.environ[key]
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("PM_"):
            key, value = line.split("=", 1)
            if key in ("PM_API", "PM_GATEWAY", "PM_VIEWER", "PM_OPERATOR"):
                os.environ[key] = value
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        root = Path(tmp)
        with cluster(root), broker():
            child = subprocess.Popen(
                [sys.executable, "apps/simulator.py"],
                env={**os.environ, "PM_GATEWAY_DB": str(root / "gateway.db")},
            )
            try:
                i = exercise(root, "source_lab")
                before = snapshot(root, "source_lab")
                archive = root / "backup.dump"
                subprocess.run(
                    [
                        "pg_dump",
                        "-h",
                        root,
                        "-U",
                        "robot",
                        "-Fc",
                        "-f",
                        archive,
                        "source_lab",
                    ],
                    check=True,
                )
                subprocess.run(
                    [
                        "pg_restore",
                        "-h",
                        root,
                        "-U",
                        "robot",
                        "--exit-on-error",
                        "-d",
                        "recovered_lab",
                        archive,
                    ],
                    check=True,
                )
                assert snapshot(root, "recovered_lab") == before
                exercise(root, "recovered_lab", i)
                return {k: len(v) for k, v in before.items()}
            finally:
                child.terminate()
                child.wait(10)


if __name__ == "__main__":
    summary = {"passed": False}
    try:
        summary.update(counts=drill(), passed=True)
    finally:
        print(json.dumps(summary))
        Path("recovery-report.json").write_text(json.dumps(summary, indent=2))
