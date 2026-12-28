"""Single gateway owner. Never resume work on startup."""

import json
import sqlite3
from contextlib import closing, contextmanager
from uuid import uuid4

from pm_robot import now
from pm_robot.domain.contracts import command, command_digest, validate


class CommandConflict(ValueError):
    """The same command key was used for different canonical payloads."""


class Journal:
    def __init__(self, path):
        self.path = path
        with self.transaction() as db:
            db.execute(
                "create table if not exists seen(id text primary key, stamp integer)"
            )
            db.execute(
                "create table if not exists refusals(at text,topic text,reason text)"
            )
            db.execute("""create table if not exists lifecycle(
                id text,action text,digest text,phase text,event text,
                token text unique,confirmed integer default 0, last_sent integer default 0,
                primary key(id,action))""")
            db.execute("""create table if not exists transitions(
                id text, action text, phase text, event text, primary key(id,action,phase))""")
            db.execute(
                "create index if not exists replay_due on lifecycle(last_sent) where confirmed=0 and token is not null"
            )
            for i, action in db.execute(
                "select id,action from lifecycle where token is null"
            ).fetchall():
                self._advance(
                    db,
                    i,
                    action,
                    "interrupted" if action == "inspection" else "rejected",
                    "gateway restart",
                )

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("begin immediate")
            yield db

    def reject(self, topic, reason):
        with self.transaction() as db:
            db.execute("insert into refusals values(?,?,?)", (now(), topic, reason))

    def reserve(self, d, reason=None):
        i, action = d["inspection_id"], d["action"]
        digest = command_digest(d)
        with self.transaction() as db:
            row = db.execute(
                "select digest,event from lifecycle where id=? and action=?",
                (i, action),
            ).fetchone()
            if row:
                if row[0] != digest:
                    raise CommandConflict("command payload conflict")
                return False, json.loads(row[1])

            validate(d, command)
            fresh = db.execute(
                "insert or ignore into seen values(?,unixepoch())", (i,)
            ).rowcount
            if action == "inspection" and not fresh:
                reason = "cancelled or legacy reservation"
            db.execute(
                "insert into lifecycle(id,action,digest) values(?,?,?)",
                (i, action, digest),
            )
            return not reason, self._advance(
                db, i, action, "rejected" if reason else "received", reason
            )

    def advance(self, i, action, phase, reason=None):
        with self.transaction() as db:
            return self._advance(db, i, action, phase, reason)

    def _advance(self, db, i, action, phase, reason):
        digest, previous, event, token = db.execute(
            "select digest,phase,event,token from lifecycle where id=? and action=?",
            (i, action),
        ).fetchone()
        if previous == phase:
            return json.loads(event)
        if token or (phase == "started" and previous != "received"):
            raise RuntimeError("invalid lifecycle transition")
        data = dict(
            inspection_id=i, action=action, digest=digest, time=now(), reason=reason
        )
        if phase not in ("received", "started"):
            token = uuid4().hex
            data["result_id"] = token
        data[
            "status"
            if token and action == "inspection" and phase != "rejected"
            else "phase"
        ] = phase
        db.execute(
            "insert into transitions values(?,?,?,?)",
            (i, action, phase, json.dumps(data)),
        )
        db.execute(
            "update lifecycle set phase=?,event=?,token=?,last_sent=unixepoch() where id=? and action=?",
            (phase, json.dumps(data), token, i, action),
        )
        return data

    def confirm(self, d):
        if not all(
            isinstance(d.get(k), str)
            for k in ("inspection_id", "action", "result_id", "digest", "outcome")
        ):
            raise ValueError("malformed confirmation")
        with self.transaction() as db:
            if not db.execute(
                "update lifecycle set confirmed=1 where id=? and action=? and token=? and digest=? and phase=?",
                (
                    d["inspection_id"],
                    d["action"],
                    d["result_id"],
                    d["digest"],
                    d["outcome"],
                ),
            ).rowcount:
                raise ValueError("unknown confirmation")

    def pending(self):
        with self.transaction() as db:
            rows = db.execute("""select token,event from lifecycle where token is not null
                and confirmed=0 and last_sent<=unixepoch()-2 order by last_sent,rowid limit 10""").fetchall()
            db.executemany(
                "update lifecycle set last_sent=unixepoch() where token=?",
                [(t,) for t, _ in rows],
            )
            return [json.loads(event) for _, event in rows]
