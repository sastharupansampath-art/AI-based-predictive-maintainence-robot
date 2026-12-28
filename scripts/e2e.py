import base64
import json
import os
import sys
import time
from urllib.request import Request, urlopen

session = None
until = 0


def api(path, body=None):
    global session, until
    if path != "v1/session" and time.monotonic() > until:
        session = api("v1/session", {})["token"]
        until = time.monotonic() + 1600
    token = base64.b64encode(
        ("operator:" + os.environ["PM_OPERATOR"]).encode()
    ).decode()
    with urlopen(
        Request(
            f"http://127.0.0.1:{int(os.getenv('PM_HTTP_PORT', '8080'))}/api/" + path,
            json.dumps(body).encode() if body is not None else None,
            {
                "Authorization": "Basic " + token
                if path == "v1/session"
                else "Bearer " + session,
                "Content-Type": "application/json",
                "X-PM": "1",
            },
        ),
        timeout=5,
    ) as r:
        return json.load(r)


def run(scenario):
    for _ in range(40):
        if api("health")["robot"] == "idle":
            break
        time.sleep(0.25)
    i = api("inspections", {"scenario": scenario})["inspection_id"]
    for _ in range(140):
        time.sleep(0.2)
        if not api("health")["active"]:
            break
    r = api("reports/" + i)
    status = r["inspection"]["status"]
    # The broker callback is drained independently of the terminal result.
    for _ in range(20):
        command = next(c for c in r["delivery"] if c["action"] == "inspection")
        if command["broker_at"]:
            break
        time.sleep(0.1)
        r = api("reports/" + i)
    assert command["broker_code"] == 0 and command["local_at"] and command["broker_at"]
    assert command["received"] and command["started"] and command["terminal"] == status
    assert command["gateway_result"]["status"] == status
    data = r["readings"]
    print(scenario, status, len(data), flush=True)
    assert status == {"offline": "timeout", "obstacle": "blocked"}.get(
        scenario, "completed"
    )
    if status == "completed":
        assert len(data) == 100 == len({d["message_id"] for d in data})
        if scenario != "normal":
            assert (
                r["alerts"]
                and api("alerts/" + r["alerts"][0]["message_id"] + "/ack", {})[
                    "acknowledged"
                ]
            )

    return i


if __name__ == "__main__":
    for scenario in sys.argv[1:] or [
        "normal",
        "overheating",
        "obstacle",
        "offline",
        "load",
        "missing",
        "invalid",
        "vibration",
    ]:
        run(scenario)
