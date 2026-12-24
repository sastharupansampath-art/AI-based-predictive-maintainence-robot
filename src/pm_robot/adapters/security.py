import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from collections import deque

from flask import g, request
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash


def protect(app, db):
    secure = os.getenv("PM_SECURE") == "1"
    hashes = {}
    for role in ("operator", "viewer"):
        name = "PM_" + role.upper()
        if os.getenv(name + "_HASH"):
            hashes[role] = os.environ[name + "_HASH"]
        else:
            password = os.environ[name]
            if len(password) < 24 or secure:
                raise RuntimeError("provide distinct password hashes for TLS mode")
            hashes[role] = generate_password_hash(password)
    if hashes["operator"] == hashes["viewer"] or (
        os.getenv("PM_OPERATOR") and os.getenv("PM_OPERATOR") == os.getenv("PM_VIEWER")
    ):
        raise RuntimeError("distinct credentials required")
    sessions = {}
    attempts = {}
    lock = threading.Lock()

    @app.errorhandler(Exception)
    def error(exc):
        code = (
            exc.code
            if isinstance(exc, HTTPException)
            else 503
            if isinstance(exc, sqlite3.Error)
            else 500
        )
        logging.error(
            json.dumps(
                dict(event="request_error", kind=type(exc).__name__, status=code)
            )
        )
        return {
            "error": exc.name
            if isinstance(exc, HTTPException)
            else "service unavailable"
        }, code

    @app.before_request
    def auth():
        if not request.path.startswith("/api/"):
            return
        now = time.monotonic()
        auth = request.authorization
        token = (
            auth.token
            if auth and auth.type == "bearer"
            else request.cookies.get("pm")
            if not auth
            else None
        )
        with lock:
            for key in list(sessions):
                if sessions[key][1] <= now:
                    del sessions[key]
            role, expires = sessions.get(token, (None, 0))
            q = attempts.setdefault(request.remote_addr, deque())
            while q and q[0] < now - 60:
                q.popleft()
            if not role and len(q) >= int(os.getenv("PM_LOGIN_LIMIT", "10")):
                return {"error": "retry later"}, 429
            if not role:
                q.append(now)
        if (
            not role
            and auth
            and auth.type == "basic"
            and auth.username in hashes
            and check_password_hash(hashes[auth.username], auth.password or "")
        ):
            role = auth.username
            token = secrets.token_urlsafe(32)
            expires = now + 1800
            with lock:
                if now in q:
                    q.remove(now)
                if len(sessions) >= 512:
                    sessions.pop(next(iter(sessions)))
                sessions[token] = (role, expires)
            g.issue = token
        if not role:
            return (
                {"error": "authentication required"},
                401,
                {"WWW-Authenticate": 'Basic realm="Robot"'},
            )
        g.actor, g.token, g.expiry = role, token, expires
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("X-PM") != "1" or (
                role != "operator" and request.endpoint not in ("login", "logout")
            ):
                return {"error": "operator or CSRF header required"}, 403

    @app.post("/api/v1/session")
    def login():
        return {
            "token": g.token,
            "role": g.actor,
            "expires_in": max(0, int(g.expiry - time.monotonic())),
        }

    @app.delete("/api/v1/session")
    def logout():
        with lock:
            sessions.pop(g.token, None)
        g.clear = True
        return {"revoked": True}

    @app.after_request
    def audit(r):
        if g.get("clear"):
            r.delete_cookie("pm", path="/api")
        elif g.get("issue"):
            r.set_cookie(
                "pm",
                g.issue,
                max_age=1800,
                httponly=True,
                secure=secure,
                samesite="Strict",
                path="/api",
            )
        if request.path.startswith("/api/") and (
            r.status_code >= 400
            or request.method not in ("GET", "HEAD")
            or g.get("issue")
        ):
            try:
                db.record(
                    g.get("actor", "anonymous"),
                    request.endpoint or "unknown",
                    r.status_code,
                )
            except sqlite3.Error:
                logging.error('{"event":"audit_unavailable"}')
        return r

    def active(token):
        with lock:
            return sessions.get(token, (None, 0))[1] > time.monotonic()

    return active
