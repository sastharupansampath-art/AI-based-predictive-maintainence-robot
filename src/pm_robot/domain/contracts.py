import json
import math
from datetime import UTC, datetime
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker

from pm_robot import CFG, IDENT, ROOT, now

FIELDS = [
    "vibration_rms",
    "vibration_peak",
    "temperature",
    "motor_current",
    "motor_voltage",
    "obstacle_distance",
]


def validator(name):
    return Draft202012Validator(
        json.loads((ROOT / f"contracts/{name}.v1.schema.json").read_text()),
        format_checker=FormatChecker(),
    )


telemetry = validator("telemetry")
command = validator("inspection_command")


def validate(d, kind=telemetry):
    kind.validate(d)
    if kind is telemetry and d["sequence_number"] >= CFG["samples"]:
        raise ValueError("sequence outside inspection")
    age = (
        datetime.now(UTC) - datetime.fromisoformat(d["event_time_utc"])
    ).total_seconds()
    if not -2 <= age <= 5 or not IDENT.items() <= d.items():
        raise ValueError("stale or wrong source")
    for m in d.get("measurements", {}).values():
        if m["value"] is not None and not math.isfinite(m["value"]):
            raise ValueError("nonfinite")


def packet(i, n, values, device="sim"):
    return dict(
        IDENT,
        inspection_id=i,
        sequence_number=n,
        event_time_utc=now(),
        device_id=device,
        message_id=uuid4().hex,
        sample_window_ms=round(1000 / CFG["hz"]),
        measurements={
            k: dict(value=v, quality="missing" if v is None else "good")
            for k, v in zip(FIELDS, values, strict=True)
        },
    )


def command_digest(data):
    import hashlib

    return hashlib.sha256(
        json.dumps(data, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
