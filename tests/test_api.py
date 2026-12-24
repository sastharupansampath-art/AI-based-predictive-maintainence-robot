from types import SimpleNamespace

import numpy as np
import pytest

from apps.api import create_app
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
    s.receive("state", dict(status="idle", mode="simulation"))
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
        ("normal", "NORMAL"),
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
    if state != "NORMAL":
        assert post("alerts/" + p["message_id"] + "/ack", {}).json["acknowledged"]
    assert post("stop", {}).status_code == 202
