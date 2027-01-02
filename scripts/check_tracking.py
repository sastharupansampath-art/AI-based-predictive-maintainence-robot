"""Check the Git index without printing any file contents."""

import json
import subprocess
from pathlib import PurePosixPath


def sensitive(path):
    p = PurePosixPath(path.lower())
    return (
        bool(set(p.parts) & {"datasets", "models", "archives", "reports"})
        or p.name.endswith(
            (
                ".env",
                ".passwd",
                ".pem",
                ".key",
                ".crt",
                ".p12",
                ".pfx",
                ".dump",
                ".csv",
                ".joblib",
                ".pkl",
                ".meta.json",
                "-report.json",
            )
        )
        or (p.name.startswith(".env.") and p.name != ".env.example")
        or any(s.startswith((".db", ".sqlite")) for s in p.suffixes)
    )


if __name__ == "__main__":
    files = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    if any(map(sensitive, files)):
        raise SystemExit("Generated or sensitive path in Git index")
    template = json.loads(
        subprocess.check_output(["git", "show", ":config/calibration.json"])
    )
    if (
        template["status"] != "uncalibrated"
        or template["channels"]
        or template["board_id"]
    ):
        raise SystemExit("Keep deployment calibration outside Git")
