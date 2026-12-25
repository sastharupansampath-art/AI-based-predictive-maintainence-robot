"""Measure an isolated demo using the default 100-window inspection profile."""

import argparse
import json
import time

from e2e import api, run

parser = argparse.ArgumentParser()
parser.add_argument("--seconds", type=int, default=7200)
args = parser.parse_args()
base = api("v1/metrics")
if base["mode"] != "simulation" or base["active"] or base["robot"] != "idle":
    raise RuntimeError("idle simulation required")
start = time.monotonic()
cycles = failed = peak = 0
while time.monotonic() - start < args.seconds:
    try:
        run(("normal", "load", "vibration", "overheating")[cycles % 4])
    except Exception as exc:
        print(type(exc).__name__, flush=True)
        failed += 1
        time.sleep(2)
    cycles += 1
    h = api("v1/metrics")
    elapsed = time.monotonic() - start
    peak = max(peak, h["rss"])
    stats = dict(
        seconds=round(elapsed, 2),
        attempts=cycles,
        failures=failed,
        inspection_error_rate=failed / cycles,
        expected=cycles * 100,
        delivered=h["delivered"] - base["delivered"],
        mqtt_errors=h["errors"] - base["errors"],
        reconnects=h["reconnects"] - base["reconnects"],
        api_cpu_percent=round(
            100 * (h["cpu_seconds"] - base["cpu_seconds"]) / elapsed, 2
        ),
        rss_initial=base["rss"],
        rss_peak=peak,
        rss_last=h["rss"],
        db_growth_bytes=h["db_bytes"] - base["db_bytes"],
    )
    print(json.dumps(stats), flush=True)
if (
    not cycles
    or failed
    or stats["expected"] != stats["delivered"]
    or stats["mqtt_errors"]
):
    raise SystemExit(1)
