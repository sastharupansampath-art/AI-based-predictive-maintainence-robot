import hmac
import json
import os
import sqlite3
import threading
import time

from flask import Flask, Response, render_template, request
from jsonschema import ValidationError
from waitress import serve

from pm_robot import IDENT, MODE, ROOT
from pm_robot.adapters.mqtt import Bus
from pm_robot.adapters.sql import Store
from pm_robot.application.service import Service


def create_app(service=None):
    app = Flask(
        __name__,
        template_folder=str(ROOT / "dashboard/templates"),
        static_folder=str(ROOT / "dashboard/static"),
    )
    app.config["MAX_CONTENT_LENGTH"] = 16384
    keys = [os.environ["PM_OPERATOR"], os.environ["PM_VIEWER"]]
    if any(len(k) < 24 for k in keys) or keys[0] == keys[1]:
        raise RuntimeError("distinct long credentials required")
    if service is None:
        service = Service(Store(os.getenv("PM_DB", "robot.db")))
        service.bus = Bus(
            "api", ["telemetry", "state", "results/inspection"], service.receive
        )
        service.bus.start()
        threading.Thread(target=service.watchdog, daemon=True).start()
    db = service.db

    @app.before_request
    def auth():
        if not request.path.startswith("/api/"):
            return
        a = request.authorization
        if (
            not a
            or a.type != "basic"
            or a.username not in ("operator", "viewer")
            or not hmac.compare_digest(
                (a.password or "").encode(), keys[int(a.username == "viewer")].encode()
            )
        ):
            return (
                {"error": "authentication required"},
                401,
                {"WWW-Authenticate": 'Basic realm="Robot"'},
            )
        if request.method == "POST" and (
            a.username != "operator" or request.headers.get("X-PM") != "1"
        ):
            return {"error": "operator required"}, 403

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
        limit = request.args.get("limit", 100, type=int)
        rows = db.rows(
            name if name in ("alerts", "inspections") else "telemetry",
            request.args.get("id"),
            min(1000, max(1, limit)),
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
            alerts=db.rows("alerts", i, 1000),
            readings=db.rows("telemetry", i, 1000),
        )

    @app.post("/api/inspections")
    def start():
        d = request.get_json(silent=True)
        if not isinstance(d, dict):
            return {"error": "JSON object required"}, 400
        return service.request(d.get("scenario", "normal"))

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
        def events():
            while True:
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

    return app


if __name__ == "__main__":
    serve(create_app(), host="127.0.0.1", port=8080, threads=12)
