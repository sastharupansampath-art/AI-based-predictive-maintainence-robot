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
    time.sleep(6)
    assert api("health")["robot"] == "offline"
    assert api("health")["active"] is None
    print("interrupted", api("reports/" + i)["inspection"]["status"])
finally:
    subprocess.run(["docker", "compose", "start", "broker"], check=True)
for _ in range(40):
    if api("health")["broker"] and api("health")["robot"] == "idle":
        break
    time.sleep(0.5)
run("normal")
