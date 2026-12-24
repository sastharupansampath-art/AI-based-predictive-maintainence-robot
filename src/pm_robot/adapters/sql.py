import json
import sqlite3
from contextlib import closing, contextmanager

from pm_robot import MODE, now
from pm_robot.domain.contracts import validate


class Store:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.execute("pragma journal_mode=WAL")
            if db.execute("pragma user_version").fetchone()[0] == 0:
                db.executescript("""
    BEGIN;
    CREATE TABLE inspections(inspection_id TEXT PRIMARY KEY, scenario TEXT, mode TEXT, started TEXT, status TEXT, ended TEXT);
    CREATE UNIQUE INDEX busy ON inspections(status) WHERE status='running';
    CREATE TABLE telemetry(message_id TEXT PRIMARY KEY,inspection_id TEXT REFERENCES inspections,seq INTEGER,data TEXT,assessment TEXT,UNIQUE(inspection_id,seq));
    CREATE TABLE alerts(message_id TEXT PRIMARY KEY REFERENCES telemetry,inspection_id TEXT,severity TEXT,reason TEXT,created TEXT,acknowledged TEXT);
    CREATE INDEX alert_history ON alerts(inspection_id,created);
    PRAGMA user_version=1;
    COMMIT;
    """)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("pragma foreign_keys=ON")
            yield db

    def start(self, i, scenario):
        with self.connect() as db:
            db.execute(
                "insert into inspections values(?,?,?,?,'running',null)",
                (i, scenario, MODE, now()),
            )

    def finish(self, i, status):
        with self.connect() as db:
            db.execute(
                "update inspections set status=?,ended=? where inspection_id=? and status='running'",
                (status, now(), i),
            )

    def save(self, d, assess):
        validate(d)
        i = d["inspection_id"]
        with self.connect() as db:
            db.execute("begin immediate")
            if not db.execute(
                "select 1 from inspections where inspection_id=? and status='running' and mode=?",
                (i, MODE),
            ).fetchone():
                raise ValueError("inactive")
            prev = db.execute(
                "select * from telemetry where inspection_id=? order by seq desc limit 1",
                (i,),
            ).fetchone()
            if prev and d["sequence_number"] <= prev["seq"]:
                raise ValueError("duplicate or late")
            d["received_at_utc"] = now()
            a = assess(d, json.loads(prev["data"]) if prev else None)
            db.execute(
                "insert into telemetry values(?,?,?,?,?)",
                (
                    d["message_id"],
                    i,
                    d["sequence_number"],
                    json.dumps(d),
                    json.dumps(a),
                ),
            )
            if a["state"] != "NORMAL" and (
                not prev or json.loads(prev["assessment"])["state"] != a["state"]
            ):
                db.execute(
                    "insert into alerts values(?,?,?,?,?,null)",
                    (d["message_id"], i, a["state"], ", ".join(a["reasons"]), now()),
                )
            return a

    def acknowledge(self, message):
        with self.connect() as db:
            return bool(
                db.execute(
                    "update alerts set acknowledged=? where message_id=? and acknowledged is null",
                    (now(), message),
                ).rowcount
            )

    def rows(self, table, i=None, limit=100):
        if table not in ("inspections", "alerts", "telemetry"):
            raise ValueError("table")
        with self.connect() as db:
            query = (
                f"select * from {table} "
                + ("where inspection_id=? " if i else "")
                + "order by rowid desc limit ?"
            )
            rows = [dict(r) for r in db.execute(query, (i, limit) if i else (limit,))]
            if table == "telemetry":
                return [
                    dict(json.loads(r["data"]), assessment=json.loads(r["assessment"]))
                    for r in rows
                ]
            return rows
