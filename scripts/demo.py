"""Local demo supervisor. Run from checkout root after installation."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def main():
    def exit_demo(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, exit_demo)
    if not Path(".env").exists():
        subprocess.run([sys.executable, "scripts/setup.py"], check=True)
    keys = dict(
        line.split("=", 1)
        for line in Path(".env").read_text().splitlines()
        if line.startswith("PM_")
    )
    subprocess.run(["docker", "compose", "up", "-d"], check=True)
    processes = []
    try:
        for script, roles in [
            ("api", ["PM_OPERATOR", "PM_VIEWER", "PM_API"]),
            ("simulator", ["PM_GATEWAY"]),
        ]:
            env = {k: v for k, v in os.environ.items() if not k.startswith("PM_")}
            env.update({k: keys[k] for k in roles})
            processes.append(
                subprocess.Popen([sys.executable, "apps/" + script + ".py"], env=env)
            )
        print(
            "Open http://127.0.0.1:8080 after startup. Use operator and PM_OPERATOR from .env.",
            flush=True,
        )
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
        raise RuntimeError("demo process stopped")
    except KeyboardInterrupt:
        pass
    finally:
        for p in processes:
            p.terminate()
        for p in processes:
            p.wait()


if __name__ == "__main__":
    main()
