"""Exercise real QoS 1 redelivery on an isolated throwaway Mosquitto listener."""

import json
import os
import sqlite3
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import paho.mqtt.client as mqtt

from pm_robot import IDENT, MODE, now
from pm_robot.adapters.gateway import Gateway
from pm_robot.adapters.mqtt import PREFIX


@contextmanager
def broker():
    container = subprocess.check_output(
        ["docker", "compose", "run", "--rm", "-d", "-p", "127.0.0.1::1883", "broker"],
        text=True,
    ).strip()
    try:
        port = int(
            subprocess.check_output(
                ["docker", "port", container, "1883/tcp"], text=True
            )
            .strip()
            .split(":")[-1]
        )
        os.environ.update(PM_HOST="127.0.0.1", PM_PORT=str(port))
        yield port
    finally:
        subprocess.run(["docker", "stop", container], check=True)


def check(port):
    producer = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
    producer.username_pw_set("api", os.environ["PM_API"])
    for _ in range(50):
        try:
            producer.connect("127.0.0.1", port)
            break
        except ConnectionRefusedError:
            time.sleep(0.1)
    else:
        raise RuntimeError("broker unavailable")
    producer.loop_start()
    executions = []
    deliveries = []
    acknowledgements = []
    try:
        for attempt in range(5):
            g = Gateway()
            if attempt >= 3:
                g.emergency.set()
            ready = threading.Event()
            handled = threading.Event()
            done = threading.Event()
            client = g.bus.client
            client.on_subscribe = lambda *_: ready.set()
            callback = client.on_message
            ack = client.ack

            def observed_ack(mid, qos):
                with g.journal.transaction() as db:
                    phase = db.execute(
                        "select phase from lifecycle where id=?",
                        ("probe" if attempt < 3 else str(attempt),),
                    ).fetchone()
                    acknowledgements.append((attempt, phase))
                return ack(mid, qos)

            client.ack = observed_ack

            def observe(c, u, msg):
                deliveries.append((msg.mid, msg.dup, msg.qos))
                callback(c, u, msg)
                handled.set()

            client.on_message = observe
            if attempt == 0:

                def unavailable(*_):
                    raise sqlite3.OperationalError("injected before commit")

                g.journal.reserve = unavailable
            if attempt == 1:
                # Simulate loss after execution, before the consumer can send PUBACK.
                def approach(*_):
                    executions.append(1)
                    return 0.2

                g.device = SimpleNamespace(approach=approach)
                publish = g.publish

                def observe_result(event):
                    publish(event)
                    if event.get("status") == "blocked":
                        done.set()

                g.publish = observe_result

                def lose_ack(mid, qos):
                    assert done.wait(3)
                    return mqtt.MQTT_ERR_NO_CONN

                client.ack = lose_ack
            g.bus.start()
            try:
                assert ready.wait(5)
                if attempt == 0 or attempt >= 3:
                    d = dict(
                        IDENT,
                        inspection_id="probe" if attempt == 0 else str(attempt),
                        scenario="normal",
                        action="inspection",
                        event_time_utc=now(),
                    )
                    info = producer.publish(
                        PREFIX + "commands/inspection", json.dumps(d), qos=1
                    )
                    info.wait_for_publish(3)
                    assert info.is_published()
                assert handled.wait(5)
                if attempt == 0:
                    assert g.bus.storage_errors == 1
                if attempt == 1:
                    assert done.is_set()
                if attempt == 2:
                    with g.journal.transaction() as db:
                        assert db.execute(
                            "select count(*) from transitions where phase='started'"
                        ).fetchone() == (1,)
            finally:
                client.disconnect()
                client.loop_stop()
        assert executions == [1] and acknowledgements == [
            (2, ("blocked",)),
            (3, ("rejected",)),
            (4, ("rejected",)),
        ]
        mid = deliveries[0][0]
        assert len(deliveries) == 5 and not any(d[1] for d in deliveries[3:])
        assert deliveries[:3] == [(mid, False, 1), (mid, True, 1), (mid, True, 1)], (
            deliveries
        )
        print(
            "Mosquitto QoS 1: one start, two DUP redeliveries, one execution, durable blocked outcome and two durable latch rejections"
        )
    finally:
        producer.disconnect()
        producer.loop_stop()


if __name__ == "__main__":
    if MODE != "simulation":
        raise RuntimeError("simulation only")
    for line in Path(".env").read_text().splitlines():
        if line.startswith(("PM_GATEWAY=", "PM_API=")):
            k, v = line.split("=", 1)
            os.environ[k] = v
    with tempfile.TemporaryDirectory() as root, broker() as port:
        os.environ["PM_GATEWAY_DB"] = str(Path(root) / "gateway.db")
        check(port)
