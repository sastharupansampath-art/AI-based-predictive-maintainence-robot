import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from pm_robot import MODE, now
from pm_robot.domain.contracts import validate

BASE = """
    CREATE TABLE inspections(inspection_id TEXT PRIMARY KEY, scenario TEXT, mode TEXT, started TEXT, status TEXT, ended TEXT);
    CREATE UNIQUE INDEX busy ON inspections(status) WHERE status='running';
    CREATE TABLE telemetry(message_id TEXT PRIMARY KEY,inspection_id TEXT REFERENCES inspections,seq INTEGER,data TEXT,assessment TEXT,UNIQUE(inspection_id,seq));
    CREATE TABLE alerts(message_id TEXT PRIMARY KEY REFERENCES telemetry,inspection_id TEXT,severity TEXT,reason TEXT,created TEXT,acknowledged TEXT);
    CREATE INDEX alert_history ON alerts(inspection_id,created);
    """
UPGRADE = """
CREATE INDEX IF NOT EXISTS started_idx ON inspections(started);
CREATE TABLE IF NOT EXISTS audit(at TEXT,actor TEXT,operation TEXT,status INTEGER);
CREATE TABLE IF NOT EXISTS rejected(at TEXT,topic TEXT,reason TEXT);
CREATE TABLE IF NOT EXISTS requests(key TEXT PRIMARY KEY,fingerprint TEXT,body TEXT,status INTEGER,created TEXT);
"""


OUTBOX = """
CREATE TABLE IF NOT EXISTS outbox(
 inspection_id TEXT REFERENCES inspections ON DELETE CASCADE, action TEXT,
 payload TEXT, persisted TEXT, attempts INTEGER DEFAULT 0, attempted TEXT,
 local_at TEXT, broker_at TEXT, broker_code INTEGER, received TEXT, started TEXT,
 terminal TEXT, reason TEXT, finished TEXT, PRIMARY KEY(inspection_id, action))
"""


class Postgres:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, args=()):
        if sql == "begin immediate":
            sql = "LOCK TABLE telemetry IN SHARE ROW EXCLUSIVE MODE"
        return self.conn.execute(sql.replace("?", "%s"), args)


class Store:
    def __init__(self, path):
        self.path = path
        self.pg = str(path).startswith(("postgresql://", "postgres://"))
        with self.connect() as db:
            if self.pg:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS migrations(version integer primary key)"
                )
                if not db.execute(
                    "SELECT 1 FROM migrations WHERE version=1"
                ).fetchone():
                    db.execute(BASE)
                    db.execute("INSERT INTO migrations VALUES (1)")
                db.execute(UPGRADE)
                db.execute("INSERT INTO migrations VALUES (2) ON CONFLICT DO NOTHING")
            else:
                db.execute("pragma journal_mode=WAL")
                version = db.execute("pragma user_version").fetchone()[0]
                if version > 3:
                    raise RuntimeError("newer schema")
                if version < 2:
                    db.executescript(
                        "BEGIN;"
                        + (BASE if not version else "")
                        + UPGRADE
                        + "PRAGMA user_version=2; COMMIT;"
                    )

            db.execute(OUTBOX)
            db.execute("""create table if not exists gateway_results(
                inspection_id text, action text, event text, primary key(inspection_id,action),
                foreign key(inspection_id,action) references outbox(inspection_id,action) on delete cascade)""")
            db.execute(
                "INSERT INTO migrations VALUES (3) ON CONFLICT DO NOTHING"
                if self.pg
                else "pragma user_version=3"
            )
            db.execute(
                "create index if not exists pending_commands on outbox(persisted) where terminal is null"
            )

    @contextmanager
    def connect(self):
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row

            try:
                with psycopg.connect(
                    self.path,
                    row_factory=dict_row,
                    connect_timeout=3,
                    options="-c statement_timeout=3000 -c lock_timeout=2000",
                ) as conn:
                    yield Postgres(conn)
            except psycopg.IntegrityError as e:
                raise sqlite3.IntegrityError("constraint") from e
            except psycopg.Error as e:
                raise sqlite3.OperationalError("database unavailable") from e
            return
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("pragma foreign_keys=ON")
            yield db

    def record(self, actor, operation, status):
        with self.connect() as db:
            db.execute(
                "insert into audit values(?,?,?,?)", (now(), actor, operation, status)
            )

    def reject(self, topic, reason):
        with self.connect() as db:
            db.execute("insert into rejected values(?,?,?)", (now(), topic, reason))

    def ready(self):
        try:
            with self.connect() as db:
                db.execute("select 1 from inspections limit 1")
            return True
        except sqlite3.Error:
            return False

    def prune(self, days):
        if days <= 0:
            return
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with self.connect() as db:
            for table in ("alerts", "telemetry"):
                db.execute(
                    f"delete from {table} where inspection_id in (select inspection_id from inspections where ended<?)",
                    (cutoff,),
                )
            db.execute("delete from inspections where ended<?", (cutoff,))
            for table in ("audit", "rejected"):
                db.execute(f"delete from {table} where at<?", (cutoff,))
            db.execute("delete from requests where created<?", (cutoff,))

    def once(self, key, fingerprint, operation):
        # Persist the chosen inspection ID before releasing the reservation lock.
        stamp = now()
        i = uuid4().hex
        pending = json.dumps({"inspection_id": i})
        with self.connect() as db:
            inserted = db.execute(
                "insert into requests values(?,?,?,102,?) on conflict do nothing",
                (key, fingerprint, pending, stamp),
            ).rowcount
            if not inserted:
                row = db.execute(
                    "select * from requests where key=?", (key,)
                ).fetchone()
                if not row or row["fingerprint"] != fingerprint:
                    return {"error": "key conflict"}, 409
                if row["status"] is None:
                    return {
                        "error": "legacy reservation requires inspection reconciliation"
                    }, 422
                body = json.loads(row["body"])
                if row["status"] != 102:
                    return body, row["status"]
                if datetime.now(UTC) - datetime.fromisoformat(
                    row["created"]
                ) < timedelta(seconds=30):
                    return {"error": "pending"}, 409
                i = body["inspection_id"]
                if not db.execute(
                    "update requests set created=? where key=? and created=? and status=102",
                    (stamp, key, row["created"]),
                ).rowcount:
                    return {"error": "pending"}, 409
                previous = db.execute(
                    "select status from inspections where inspection_id=?", (i,)
                ).fetchone()
                if previous:
                    body, status = (
                        ({"error": "disconnected"}, 503)
                        if previous["status"] == "disconnected"
                        else (body, 202)
                    )
                    db.execute(
                        "update requests set body=?,status=? where key=?",
                        (json.dumps(body), status, key),
                    )
                    return body, status
        body, status = operation(i, (key, stamp))
        with self.connect() as db:
            if not db.execute(
                "update requests set body=?,status=? where key=? and created=? and status=102",
                (json.dumps(body), status, key, stamp),
            ).rowcount:
                return {"error": "reservation changed"}, 409
        return body, status

    def start(self, i, scenario, lease=None, cmd=None):
        with self.connect() as db:
            if (
                lease
                and not db.execute(
                    "update requests set created=created where key=? and created=? and status=102",
                    lease,
                ).rowcount
            ):
                raise sqlite3.IntegrityError("expired reservation")
            db.execute(
                "insert into inspections values(?,?,?,?,'running',null)",
                (i, scenario, MODE, now()),
            )

            if cmd:
                self.enqueue(db, cmd)

    @staticmethod
    def enqueue(db, cmd):
        db.execute(
            "insert into outbox(inspection_id,action,payload,persisted) values(?,?,?,?) on conflict do nothing",
            (cmd["inspection_id"], cmd["action"], json.dumps(cmd), now()),
        )

    def queue_stop(self, cmd):
        with self.connect() as db:
            self.enqueue(db, cmd)

    def store_result(self, event):
        key = (event["inspection_id"], event["action"])
        payload = json.dumps(event, sort_keys=True, allow_nan=False)
        with self.connect() as db:
            db.execute(
                "insert into gateway_results values(?,?,?) on conflict do nothing",
                (*key, payload),
            )
            saved = db.execute(
                "select event from gateway_results where inspection_id=? and action=?",
                key,
            ).fetchone()
            if saved["event"] != payload:
                raise ValueError("conflicting terminal event")

    def commands(self, i=None):
        with self.connect() as db:
            rows = db.execute(
                "select * from outbox where "
                + ("inspection_id=?" if i else "terminal is null")
                + " order by persisted",
                (i,) if i else (),
            ).fetchall()
            result = [dict(row) for row in rows]
            if i:
                events = db.execute(
                    "select action,event from gateway_results where inspection_id=?",
                    (i,),
                ).fetchall()
                by_action = {e["action"]: json.loads(e["event"]) for e in events}
                for r in result:
                    r["gateway_result"] = by_action.get(r["action"])
            return result

    def mark(self, i, action, **fields):
        allowed = {
            "attempts",
            "attempted",
            "local_at",
            "broker_at",
            "broker_code",
            "received",
            "started",
            "terminal",
            "reason",
            "finished",
        }
        if not fields.keys() <= allowed:
            raise ValueError("unknown delivery field")
        with self.connect() as db:
            db.execute(
                "update outbox set "
                + ",".join(k + "=?" for k in fields)
                + " where inspection_id=? and action=?",
                (*fields.values(), i, action),
            )

    def finish(self, i, status, cmd=None):
        with self.connect() as db:
            db.execute(
                "update inspections set status=?,ended=? where inspection_id=? and status='running'",
                (status, now(), i),
            )

            db.execute(
                "update outbox set terminal=?,finished=? where inspection_id=? and action='inspection' and terminal is null",
                (status, now(), i),
            )
            if cmd:
                self.enqueue(db, cmd)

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
            if a["state"] not in ("NORMAL", "HEALTHY") and (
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

    def rows(self, table, i=None, limit=100, offset=0):
        if table not in ("inspections", "alerts", "telemetry"):
            raise ValueError("table")
        with self.connect() as db:
            query = (
                f"select * from {table} "
                + ("where inspection_id=? " if i else "")
                + "order by "
                + (
                    {
                        "inspections": "started",
                        "alerts": "created",
                        "telemetry": "data::json->>'received_at_utc'",
                    }[table]
                    if self.pg
                    else "rowid"
                )
                + " desc limit ? offset ?"
            )
            rows = [
                dict(r)
                for r in db.execute(query, (i, limit, offset) if i else (limit, offset))
            ]
            if table == "telemetry":
                return [
                    dict(json.loads(r["data"]), assessment=json.loads(r["assessment"]))
                    for r in rows
                ]
            return rows
