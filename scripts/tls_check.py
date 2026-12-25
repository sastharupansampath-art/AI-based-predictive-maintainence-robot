"""Smoke-test broker TLS with a temporary loopback certificate and local ACLs."""

import os
import shutil
import socket
import ssl
import subprocess
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import paho.mqtt.client as mqtt


def run(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def check():
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "config"
        root.mkdir()
        root.chmod(0o755)
        for name in ("acl", "users.passwd"):
            shutil.copy("config/mqtt/" + name, root)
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
        # Disposable key only. The broker container reads as its own uid.
        for f in root.iterdir():
            f.chmod(0o644)
        cid = run(
            "docker",
            "run",
            "-d",
            "--rm",
            "-v",
            str(root) + ":/etc/robot:ro",
            "-p",
            "127.0.0.1::8883",
            "eclipse-mosquitto:2",
            "mosquitto",
            "-c",
            "/etc/robot/mosquitto-tls.conf",
        )
        try:
            port = int(run("docker", "port", cid, "8883/tcp").split(":")[-1])

            def connect(ctx):
                with (
                    socket.create_connection(("127.0.0.1", port), timeout=2) as conn,
                    ctx.wrap_socket(conn, server_hostname="127.0.0.1") as tls,
                ):
                    return tls.version()

            for retry in range(20):
                try:
                    version = connect(ssl.create_default_context(cafile=str(cert)))
                    break
                except OSError:
                    if retry == 19:
                        raise
                    time.sleep(0.25)
            try:
                connect(ssl.create_default_context())
            except ssl.SSLCertVerificationError:
                pass
            else:
                raise AssertionError("untrusted certificate accepted")
            ok = threading.Event()
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
            client.tls_set(str(cert))
            client.username_pw_set("api", os.environ["PM_API"])
            client.on_connect = lambda c, u, f, r, p: (
                ok.set() if not r.is_failure else None
            )
            client.connect("127.0.0.1", port)
            client.loop_start()
            try:
                assert ok.wait(5)
            finally:
                client.disconnect()
                client.loop_stop()
            print(
                version, "verified, untrusted certificate rejected, MQTT authenticated"
            )
        finally:
            run("docker", "stop", cid)


if __name__ == "__main__":
    check()
