import hashlib
import json
import os
import re
import signal
import sqlite3
import threading
import time
from pathlib import Path

import psutil
from flask import Flask, Response, g, render_template, request
from jsonschema import ValidationError
from waitress import serve

from pm_robot import IDENT, MODE, ROOT
from pm_robot.adapters.mqtt import Bus
from pm_robot.adapters.security import protect
from pm_robot.adapters.sql import Store
from pm_robot.application.service import Service


def create_app(service=None):
    app = Flask(
        __name__,
        template_folder=str(ROOT / "dashboard/templates"),
        static_folder=str(ROOT / "dashboard/static"),
    )
    app.config["MAX_CONTENT_LENGTH"] = 16384
    if service is None:
        service = Service(Store(os.getenv("PM_DB", "robot.db")))
        service.bus = Bus(
            "api",
            ["telemetry", "state", "results/inspection"],
            service.receive,
            service.db.reject,
        )
        service.bus.start()
        service.worker = threading.Thread(target=service.watchdog, daemon=True)
        service.worker.start()
    db = service.db

    active = protect(app, db)
    db.prune(int(os.getenv("PM_RETENTION_DAYS", "0")))

    app.extensions["inspection"] = service

    @app.get("/api/v1/metrics")
    def metrics():
        process = psutil.Process()
        times = process.cpu_times()
        size = 0
        if not db.pg:
            for suffix in ("", "-wal", "-shm"):
                try:
                    size += Path(str(db.path) + suffix).stat().st_size
                except FileNotFoundError:
                    pass
        return dict(
            service.health(),
            cpu_seconds=times.user + times.system,
            rss=process.memory_info().rss,
            db_bytes=size if not db.pg else None,
        )

    @app.get("/api/v1/ready")
    def ready():
        h = service.health()
        h["database"] = db.ready()
        return h, 200 if h["database"] and h["broker"] and h[
            "robot"
        ] != "offline" else 503

    @app.after_request
    def secure(r):
        r.headers.update(
            {
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
                "X-Content-Type-Options": "nosniff",
            }
        )
        return r

    @app.get("/")
    def dashboard():
        return render_template("index.html")

    @app.get("/api/<name>")
    def query(name):
        if name == "health":
            return service.health()
        if name in ("assets", "robots"):
            return [IDENT]
        if name not in ("history", "telemetry", "inspections", "alerts", "assessments"):
            return {"error": "not found"}, 404
        try:
            limit = int(request.args.get("limit", 100))
            offset = int(request.args.get("offset", 0))
            if not 1 <= limit <= 1000 or not 0 <= offset <= 10000000:
                raise ValueError
        except ValueError:
            return {"error": "invalid pagination"}, 400
        rows = db.rows(
            name if name in ("alerts", "inspections") else "telemetry",
            request.args.get("id"),
            limit,
            offset,
        )
        if name == "assessments":
            return [dict(r["assessment"], message_id=r["message_id"]) for r in rows]
        return rows

    @app.get("/api/reports/<i>")
    def report(i):
        rows = db.rows("inspections", i)
        if not rows:
            return {"error": "not found"}, 404
        return dict(
            inspection=rows[0],
            delivery=[
                dict(
                    {k: v for k, v in r.items() if k != "payload"},
                    created=json.loads(r["payload"])["event_time_utc"],
                )
                for r in db.commands(i)
            ],
            alerts=db.rows("alerts", i, 1000),
            readings=db.rows("telemetry", i, 1000),
        )

    @app.post("/api/inspections")
    def start():
        d = request.get_json(silent=True)
        if not isinstance(d, dict):
            return {"error": "JSON object required"}, 400
        if set(d) - {"scenario"}:
            return {"error": "unsupported field"}, 400

        def start_once(request_id=None, lease=None):
            return service.request(
                d.get("scenario", "normal"), request_id=request_id, lease=lease
            )

        key = request.headers.get("Idempotency-Key")
        if key is None:
            return start_once()
        if not re.fullmatch("[A-Za-z0-9_-]{8,80}", key):
            return {"error": "bad idempotency key"}, 400
        return db.once(
            key,
            hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest(),
            start_once,
        )

    @app.post("/api/stop")
    def stop():
        return service.request("normal", "stop")

    @app.post("/api/alerts/<m>/ack")
    def ack(m):
        return {"acknowledged": db.acknowledge(m)}

    @app.post("/api/telemetry")
    def ingest():
        if MODE == "hardware":
            return {"error": "hardware uses MQTT only"}, 403
        try:
            return service.receive("telemetry", request.get_json())
        except (ValueError, ValidationError, sqlite3.IntegrityError, OverflowError):
            return {"error": "invalid or duplicate"}, 422

    @app.get("/api/live")
    def live():
        token = g.token

        def events():
            while active(token):
                yield (
                    "data: "
                    + json.dumps(
                        dict(
                            health=service.health(),
                            latest=db.rows("telemetry", limit=1),
                        )
                    )
                    + "\n\n"
                )
                time.sleep(0.4)

        return Response(
            events(), mimetype="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    for rule in list(app.url_map.iter_rules()):
        if rule.rule.startswith("/api/") and not rule.rule.startswith("/api/v1/"):
            app.add_url_rule(
                rule.rule.replace("/api/", "/api/v1/"),
                "v1_" + rule.endpoint,
                app.view_functions[rule.endpoint],
                methods=rule.methods,
            )
    return app


if __name__ == "__main__":
    app = create_app()
    service = app.extensions["inspection"]

    def shutdown(*args):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, shutdown)
    try:
        serve(
            app,
            host=os.getenv("PM_BIND", "127.0.0.1"),
            port=int(os.getenv("PM_HTTP_PORT", "8080")),
            threads=12,
        )
    finally:
        if service.active:
            service.request("normal", "stop", "interrupted")
        service.shutdown.set()
        service.worker.join(5)
        service.bus.client.disconnect()
        service.bus.client.loop_stop()
