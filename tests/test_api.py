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
