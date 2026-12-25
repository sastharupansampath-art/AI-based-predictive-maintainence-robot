"""Read-only deployment check. Never opens the serial port."""

import base64
import importlib
import json
import os
import platform
from urllib.parse import urlparse
from urllib.request import Request, urlopen


def check():
    mode = os.getenv("PM_MODE", "simulation")
    for name in ("numpy", "paho.mqtt.client", "serial", "yaml", "jsonschema"):
        importlib.import_module(name)
    if not os.getenv("PM_SERIAL"):
        importlib.import_module("sklearn")
    elif not os.access(os.environ["PM_SERIAL"], os.R_OK | os.W_OK):
        raise RuntimeError("USB unavailable")
    print(platform.machine(), mode, "dependencies present")
    if not os.getenv("PM_VIEWER"):
        return
    url = os.getenv("PM_API_URL", "http://127.0.0.1:8080")
    if (
        urlparse(url).hostname not in ("localhost", "127.0.0.1")
        and urlparse(url).scheme != "https"
    ):
        raise ValueError("remote HTTPS required")
    auth = base64.b64encode(("viewer:" + os.environ["PM_VIEWER"]).encode()).decode()
    with urlopen(
        Request(url + "/api/v1/ready", headers={"Authorization": "Basic " + auth}),
        timeout=5,
    ) as r:
        data = json.load(r)
    if data["mode"] != mode or not data["database"] or not data["broker"]:
        raise RuntimeError("profile or dependency mismatch")
    print("API ready", data["robot"])


if __name__ == "__main__":
    check()
