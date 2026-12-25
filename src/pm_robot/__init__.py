import os
from datetime import UTC, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MODE = os.getenv("PM_MODE", "simulation")
if MODE not in ("simulation", "hardware"):
    raise ValueError("bad profile")
CFG = yaml.safe_load((ROOT / f"config/profiles/{MODE}.yaml").read_text())
if not (
    1 <= CFG["hz"] <= 20 and CFG["qos"] in (0, 1, 2) and 1 <= CFG["samples"] <= 36000
):
    raise ValueError("bad profile values")
IDENT = dict(
    site_id="lab",
    robot_id="rover",
    asset_id="motor",
    source_mode=MODE,
    schema_version="1",
)


def now():
    return datetime.now(UTC).isoformat()


if MODE == "hardware" and CFG.get("traction") != "disabled":
    raise RuntimeError("no physical driver supported")
