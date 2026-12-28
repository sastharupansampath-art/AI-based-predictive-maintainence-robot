"""Interrupt the local demo broker. Run only against an isolated simulation."""

import subprocess
import time

from e2e import api, run

if api("health")["mode"] != "simulation":
    raise RuntimeError("simulation only")
i = api("inspections", {"scenario": "normal"})["inspection_id"]
time.sleep(2)
subprocess.run(["docker", "compose", "stop", "broker"], check=True)
try:
    time.sleep(10)
    assert api("health")["robot"] == "offline"
    assert api("health")["active"] is None
    report = api("reports/" + i)
    assert report["inspection"]["status"] == "disconnected"
    print("interrupted", report["inspection"]["status"])
finally:
    subprocess.run(["docker", "compose", "start", "broker"], check=True)
for _ in range(40):
    if api("health")["broker"] and api("health")["robot"] == "idle":
        break
    time.sleep(0.5)
stop = next(r for r in api("reports/" + i)["delivery"] if r["action"] == "stop")
assert stop["terminal"] == "timeout" and stop["attempts"] == 0
run("normal")
