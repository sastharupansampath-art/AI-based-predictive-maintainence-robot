"""Isolated Linux reverse proxy and broker validation with disposable credentials."""

import base64
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.request import Request, urlopen

import paho.mqtt.client as mqtt
from werkzeug.security import generate_password_hash


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=12)


def authenticate(number, cert, password, valid):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    client.username_pw_set("api", password)
    client.tls_set(str(cert))
    connected = threading.Event()
    published = threading.Event()
    codes = []

    def result(c, u, f, r, p):
        codes.append(r.value)
        connected.set()

    def ack(c, u, m, r, p):
        codes.append(r.value)
        published.set()

    client.on_connect = result
    client.on_publish = ack
    client.connect("127.0.0.1", number)
    client.loop_start()
    try:
        assert connected.wait(5)
        if valid:
            assert codes == [0]
            client.publish("pm/v1/lab/rover/telemetry", "{}", qos=1)
            assert published.wait(5) and codes[-1] == 135
        else:
            assert codes[0] in (134, 135)
    finally:
        client.disconnect()
        client.loop_stop()


def reject_untrusted(number):
    try:
        with socket.create_connection(("127.0.0.1", number), timeout=3) as conn:
            with ssl.create_default_context().wrap_socket(
                conn, server_hostname="127.0.0.1"
            ):
                raise AssertionError("untrusted certificate accepted")
    except ssl.SSLCertVerificationError:
        return


def check():
    if not __debug__:
        raise RuntimeError("assertions required")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        work = Path(tmp)
        root = work / "config/mqtt"
        root.mkdir(parents=True)
        for name in ("acl", "mosquitto.conf"):
            shutil.copy("config/mqtt/" + name, root)
        subprocess.run(
            [sys.executable, str(Path("scripts/setup.py").resolve())],
            cwd=work,
            check=True,
        )
        secrets = dict(
            line.split("=", 1) for line in (work / ".env").read_text().splitlines()
        )
        shutil.copy("deploy/mosquitto-tls.conf", root)
        cert = root / "fullchain.pem"
        key = root / "privkey.pem"
        run(
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        )
        key.chmod(
            0o644
        )  # disposable key inside private temporary directory, container UID reads mount
        for item in root.iterdir():
            item.chmod(0o644)
        cid = run(
            "docker",
            "run",
            "-d",
            "--rm",
            "-v",
            str(root) + ":/etc/robot:ro",
            "-p",
            f"127.0.0.1:{port()}:8883",
            "eclipse-mosquitto:2",
            "mosquitto",
            "-c",
            "/etc/robot/mosquitto-tls.conf",
        )
        stack.callback(run, "docker", "stop", cid)
        number = int(run("docker", "port", cid, "8883/tcp").split(":")[-1])
        ctx = ssl.create_default_context(cafile=str(cert))
        for n in range(40):
            try:
                authenticate(number, cert, secrets["PM_API"], True)
                break
            except OSError:
                if n == 39:
                    raise
                time.sleep(0.25)
        reject_untrusted(number)
        authenticate(number, cert, "invalid", False)
        backend, https = port(), port()
        assert backend != https
        template = (
            Path("deploy/nginx.conf")
            .read_text()
            .replace("listen 443", f"listen 127.0.0.1:{https}")
            .replace("/etc/robot", str(root))
            .replace("127.0.0.1:8080", f"127.0.0.1:{backend}")
        )
        (work / "logs").mkdir()
        (work / "nginx.conf").write_text(
            "pid nginx.pid; error_log error.log; events {} http { access_log off; client_body_temp_path body; proxy_temp_path proxy; fastcgi_temp_path fastcgi; uwsgi_temp_path uwsgi; scgi_temp_path scgi;\n"
            + template
            + "\n}"
        )
        nginx = [
            "nginx",
            "-p",
            tmp + "/",
            "-c",
            str(work / "nginx.conf"),
            "-e",
            "stderr",
        ]
        run(*nginx, "-t")
        log = stack.enter_context((work / "services.log").open("w"))

        def start(args, **extra):
            env = {k: v for k, v in os.environ.items() if not k.startswith("PM_")}
            env.update(
                PM_CA=str(cert), PM_HOST="127.0.0.1", PM_PORT=str(number), **extra
            )
            proc = subprocess.Popen(args, env=env, stdout=log, stderr=log)
            stack.callback(stop, proc)
            return proc

        def api():
            return start(
                [sys.executable, "apps/api.py"],
                PM_API=secrets["PM_API"],
                PM_DB=str(work / "api.db"),
                PM_HTTP_PORT=str(backend),
                PM_SECURE="1",
                **{
                    k + "_HASH": generate_password_hash(secrets[k])
                    for k in ("PM_OPERATOR", "PM_VIEWER")
                },
            )

        start([*nginx, "-g", "daemon off;"])
        start(
            [sys.executable, "apps/simulator.py"],
            PM_GATEWAY=secrets["PM_GATEWAY"],
            PM_GATEWAY_DB=str(work / "journal.db"),
        )
        server = api()
        basic = base64.b64encode(("viewer:" + secrets["PM_VIEWER"]).encode()).decode()

        def ready():
            for _ in range(80):
                try:
                    req = Request(
                        f"https://127.0.0.1:{https}/api/v1/ready",
                        headers={"Authorization": "Basic " + basic},
                    )
                    with urlopen(req, context=ctx, timeout=2) as r:
                        assert json.load(r)["robot"] == "idle"
                        assert "Secure" in r.headers["Set-Cookie"]
                        return
                except OSError:
                    time.sleep(0.25)
            raise RuntimeError("HTTPS readiness failed")

        ready()
        reject_untrusted(https)
        with socket.create_connection(("127.0.0.1", https), timeout=3) as conn:
            conn.sendall(b"GET / HTTP/1.0\r\n\r\n")
            assert b" 400 " in conn.recv(256)
        stop(server)
        api()
        ready()
        run("docker", "restart", "-t", "1", cid)
        time.sleep(1)
        ready()
        logs = (
            (work / "services.log").read_text()
            + (work / "error.log").read_text()
            + subprocess.check_output(
                ["docker", "logs", cid], stderr=subprocess.STDOUT, text=True
            )
        )
        assert all(v not in logs for v in [*secrets.values(), basic])
        print(
            "PASS nginx -t, HTTPS and MQTT trust, credentials, ACL, plaintext rejection, API and broker recovery, log checks"
        )


if __name__ == "__main__":
    check()
