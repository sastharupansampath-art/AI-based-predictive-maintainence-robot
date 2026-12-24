"""Run on an isolated functional simulation with the default profile."""

import argparse
import time

from e2e import api, run

parser = argparse.ArgumentParser()
parser.add_argument("--seconds", type=int, default=7200)
args = parser.parse_args()
if api("health")["mode"] != "simulation":
    raise RuntimeError("simulation only")
start = time.monotonic()
cycles = 0
while time.monotonic() - start < args.seconds:
    run(("normal", "load", "vibration", "overheating")[cycles % 4])
    cycles += 1
    print(f"{cycles} inspections in {time.monotonic() - start:.1f} s", flush=True)
