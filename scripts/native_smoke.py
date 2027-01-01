"""Native broker and WSGI lifecycle smoke. Only generated simulation data."""

import base64
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps.api import create_app  # noqa: E402
from pm_robot import MODE  # noqa: E402
from pm_robot.adapters.gateway import Gateway  # noqa: E402


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def check(root):
    assert MODE == "simulation"
    os.environ.update(
        PM_DB=str(root / "records.db"),
        PM_GATEWAY_DB=str(root / "journal.db"),
        PM_HOST="127.0.0.1",
    )
    g = Gateway()
    end = threading.Event()
    worker = threading.Thread(target=g.serve, args=(end,))
    worker.start()
    app = create_app()
    service = app.extensions["inspection"]
    server = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()

    def get(path, data=None):
        basic = base64.b64encode(
            ("operator:" + os.environ["PM_OPERATOR"]).encode()
        ).decode()
        req = Request(
            f"http://127.0.0.1:{server.server_port}/" + path,
            None if data is None else json.dumps(data).encode(),
            {
                "Authorization": "Basic " + basic,
                "X-PM": "1",
                "Content-Type": "application/json",
            },
        )
        with urlopen(req, timeout=5) as response:
            return json.load(response) if path else response.read()

    try:
        for _ in range(100):
            if service.health()["robot"] == "idle":
                break
            time.sleep(0.1)
        assert get("api/v1/ready")["database"] and b"app.js" in get("")
        ref = root / "last"
        if not ref.exists():
            i = get("api/v1/inspections", {"scenario": "obstacle"})["inspection_id"]
            ref.write_text(i)
            for _ in range(50):
                if not service.active:
                    break
                time.sleep(0.1)
        assert (
            get("api/v1/reports/" + ref.read_text())["inspection"]["status"]
            == "blocked"
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
        end.set()
        worker.join(5)
        service.shutdown.set()
        service.worker.join(5)
        assert not service.worker.is_alive()
        service.bus.client.disconnect()
        service.bus.client.loop_stop()
        assert not worker.is_alive() and not thread.is_alive()


if __name__ == "__main__":
    if sys.argv[1] == "--child":
        check(Path(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = dict(os.environ, PM_PORT=str(port()))
            env.update(
                line.split("=", 1)
                for line in Path(".env").read_text().splitlines()
                if line.startswith("PM_")
            )
            config = (
                Path("config/mqtt/mosquitto.conf")
                .read_text()
                .replace("listener 1883", "listener " + env["PM_PORT"] + " 127.0.0.1")
                .replace("/mosquitto/config/", "")
            )
            conf = root / "broker.conf"
            conf.write_text(config)
            broker = subprocess.Popen([sys.argv[1], "-c", str(conf)], cwd="config/mqtt")
            try:
                for _ in range(2):
                    subprocess.run(
                        [sys.executable, __file__, "--child", tmp],
                        env=env,
                        check=True,
                        timeout=45,
                    )
                    assert broker.poll() is None
            finally:
                broker.terminate()
                broker.wait(10)
            print(
                "Native startup, dashboard, authenticated inspection, restart, SQLite persistence and shutdown passed"
            )
