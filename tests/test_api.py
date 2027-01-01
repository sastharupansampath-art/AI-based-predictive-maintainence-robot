from types import SimpleNamespace

import numpy as np
import pytest

from apps.api import create_app
from pm_robot import now
from pm_robot.adapters.simulation import sample
from pm_robot.adapters.sql import Store
from pm_robot.application.service import Service


@pytest.fixture
def client(monkeypatch, tmp_path):
    for role in ("OPERATOR", "VIEWER"):
        monkeypatch.setenv("PM_" + role, role * 5)
    s = Service(Store(tmp_path / "db"))
    s.bus = SimpleNamespace(
        client=SimpleNamespace(is_connected=lambda: True), send=lambda *args: True
    )
    s.receive("state", dict(status="idle", mode="simulation", time=now()))
    return create_app(s).test_client()


def test_auth(client):
    assert client.get("/api/health").status_code == 401
    assert (
        client.post(
            "/api/stop", auth=("viewer", "VIEWER" * 5), headers={"X-PM": "1"}
        ).status_code
        == 403
    )
    assert (
        client.post("/api/stop", auth=("operator", "OPERATOR" * 5)).status_code == 403
    )


@pytest.mark.parametrize(
    "scenario,state",
    [
        ("missing", "UNKNOWN"),
        ("invalid", "UNKNOWN"),
        ("overheating", "ALARM"),
        ("load", "ALARM"),
        ("vibration", "ALARM"),
        ("normal", "HEALTHY"),
    ],
)
def test_data(client, scenario, state):
    def post(url, d):
        return client.post(
            "/api/" + url,
            json=d,
            auth=("operator", "OPERATOR" * 5),
            headers={"X-PM": "1"},
        )

    i = post("inspections", {"scenario": scenario}).json["inspection_id"]
    p = sample(i, 0, scenario, np.random.default_rng(42))
    assert post("telemetry", p).json["state"] == state
    assert post("telemetry", p).status_code == 422
    if state != "HEALTHY":
        assert post("alerts/" + p["message_id"] + "/ack", {}).json["acknowledged"]
    assert post("stop", {}).status_code == 202


def test_session(client, monkeypatch):
    h = {"X-PM": "1"}
    token = client.post(
        "/api/v1/session", headers=h, auth=("operator", "OPERATOR" * 5)
    ).json["token"]
    h.update({"Authorization": "Bearer " + token, "Idempotency-Key": "attempt_1"})
    first = client.post("/api/v1/inspections", headers=h, json={})
    assert first.status_code == 202
    assert first.json == client.post("/api/v1/inspections", headers=h, json={}).json
    assert (
        client.post(
            "/api/v1/inspections", headers=h, json={"scenario": "load"}
        ).status_code
        == 409
    )
    assert client.get("/api/v1/history?offset=-1", headers=h).status_code == 400
    assert client.delete("/api/v1/session", headers=h).status_code == 200
    assert client.get("/api/v1/health", headers=h).status_code == 401
    monkeypatch.setenv("PM_LOGIN_LIMIT", "1")
    assert client.get("/api/v1/health", headers=h).status_code == 429


def test_viewer(client):
    h = {"X-PM": "1"}
    token = client.post(
        "/api/v1/session", auth=("viewer", "VIEWER" * 5), headers=h
    ).json["token"]
    h["Authorization"] = "Bearer " + token
    assert client.get("/api/v1/ready", headers=h).status_code == 200
    assert client.post("/api/v1/stop", headers=h).status_code == 403


def test_security_and_database_failure(client, tmp_path, caplog):
    s = client.application.extensions["inspection"]
    secret = "OPERATOR" * 5
    h = {"X-PM": "1"}
    auth = ("operator", secret)
    r = client.post("/api/v1/session", headers=h, auth=auth)
    assert (
        "HttpOnly" in r.headers["Set-Cookie"]
        and "SameSite=Strict" in r.headers["Set-Cookie"]
    )
    assert client.get("/api/v1/metrics").json["rss"] > 0
    assert (
        client.post(
            "/api/v1/inspections", headers=h, json={"scenario": "forbidden"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/inspections", headers=h, json={"scenario": "x" * 20000}
        ).status_code
        == 413
    )
    assert (
        client.get(
            "/api/v1/metrics", headers={"Authorization": "Bearer invalid"}
        ).status_code
        == 401
    )
    old = s.db.path
    s.db.path = tmp_path / "missing" / "db"
    assert client.get("/api/v1/ready").status_code == 503
    assert client.get("/api/v1/history").status_code == 503
    s.db.path = old
    assert client.get("/api/v1/ready").status_code == 200
    with s.db.connect() as conn:
        audit = str([tuple(row) for row in conn.execute("select * from audit")])
    for value in (secret, r.json["token"]):
        assert value not in caplog.text + audit


def test_health_loss(client):
    s = client.application.extensions["inspection"]
    s.last -= 10
    assert s.health()["robot"] == "offline"
    assert s.request("normal")[1] == 409


def test_concurrent_http_and_restart(client):
    from concurrent.futures import ThreadPoolExecutor

    app = client.application
    service = app.extensions["inspection"]
    sent = []
    service.bus.send = lambda topic, cmd: sent.append(cmd) or True
    h = {"X-PM": "1"}
    token = client.post(
        "/api/v1/session", headers=h, auth=("operator", "OPERATOR" * 5)
    ).json["token"]
    h.update({"Authorization": "Bearer " + token, "Idempotency-Key": "concurrent-http"})

    def post(_):
        with app.test_client() as c:
            r = c.post("/api/v1/inspections", json={}, headers=h)
            return r.status_code, r.json

    with ThreadPoolExecutor(6) as pool:
        responses = list(pool.map(post, range(6)))
    assert len(sent) == len(service.db.rows("inspections")) == 1
    assert all(status in (202, 409) for status, _ in responses)
    restarted = Service(Store(service.db.path))
    assert restarted.db.rows("inspections")[0]["status"] == "interrupted"
    restarted.bus = service.bus
    new = create_app(restarted).test_client()
    h.pop("Authorization")
    replay = new.post(
        "/api/v1/inspections", json={}, headers=h, auth=("operator", "OPERATOR" * 5)
    )
    assert (
        replay.status_code == 202
        and replay.json["inspection_id"] == sent[0]["inspection_id"]
    )
    assert len(sent) == 1


def test_openapi_response_fields():
    import yaml

    from pm_robot import ROOT

    spec = yaml.safe_load((ROOT / "docs/openapi.yaml").read_text())
    assert spec["components"]["securitySchemes"]["sessionCookie"]["name"] == "pm"
    for path in spec["paths"].values():
        for operation in path.values():
            for response in operation["responses"].values():
                assert response["description"]
                assert set(response) <= {"description", "headers", "content", "links"}
