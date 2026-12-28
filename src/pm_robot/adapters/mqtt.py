import json
import logging
import os
import sqlite3
from collections import deque

import paho.mqtt.client as mqtt
from jsonschema import ValidationError

from pm_robot import CFG, MODE, now

PREFIX = "pm/v1/lab/rover/"


class Bus:
    def __init__(self, user, topics, handler, reject=None):
        if CFG["qos"] != 1:
            raise ValueError("reliable delivery requires QoS 1")
        self.api = user == "api"
        self.receipts = deque(maxlen=128)
        self.pending = {}
        self.on_loss = None
        self.attempts = self.broker_acks = self.storage_errors = 0
        self.connections = self.errors = self.delivered = 0
        self.client = c = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            protocol=mqtt.MQTTv5,
            client_id="pm-lab-rover-api" if self.api else "pm-lab-rover-gateway",
            manual_ack=True,
        )
        c.username_pw_set(user, os.environ["PM_" + user.upper()])
        if os.getenv("PM_CA"):
            c.tls_set(os.environ["PM_CA"])
        c.reconnect_delay_set(1, 8)
        c.max_queued_messages_set(30)
        if user == "gateway":
            c.will_set(
                PREFIX + "state", json.dumps(dict(status="offline", mode=MODE)), 1, True
            )

        def connected(client, userdata, flags, code, props):
            if code.is_failure:
                logging.error("broker rejected connection")
            else:
                self.connections += 1
                client.subscribe([(PREFIX + t, CFG["qos"]) for t in topics])

        def message(client, userdata, msg):
            try:
                topic = msg.topic.removeprefix(PREFIX)
                if not self.api and msg.qos != 1:
                    raise ValueError("gateway requires QoS 1")
                if msg.retain and topic != "state":
                    raise ValueError("retained operation")
                data = json.loads(msg.payload)
                if not isinstance(data, dict):
                    raise ValueError
                handler(topic, data)
                self.delivered += int(topic == "telemetry")
            except sqlite3.Error:
                self.storage_errors += 1
                self.errors += 1
                logging.error("storage unavailable, withholding MQTT acknowledgement")
                return
            except (ValueError, KeyError, TypeError, ValidationError) as e:
                self.errors += 1
                if not reject:
                    return
                try:
                    reject(
                        topic
                        if topic in topics
                        or (
                            not self.api
                            and topic
                            in (
                                "commands/inspection",
                                "commands/stop",
                                "commands/confirm",
                            )
                        )
                        else "unknown",
                        type(e).__name__,
                    )
                except Exception:
                    self.storage_errors += 1
                    logging.error('{"event":"dead_letter_unavailable"}')
                    return
                logging.warning(
                    json.dumps(dict(event="message_rejected", error=type(e).__name__))
                )

            except Exception as exc:
                self.errors += 1
                logging.error(
                    "processing failed %s, withholding acknowledgement",
                    type(exc).__name__,
                )
                return
            if getattr(msg, "qos", 0):
                if client.ack(msg.mid, msg.qos) != mqtt.MQTT_ERR_SUCCESS:
                    self.errors += 1
                    logging.error("MQTT acknowledgement failed")

        def disconnected(*_):
            if self.on_loss:
                self.on_loss()

        def published(client, userdata, mid, code, props):
            if self.api:
                self.receipts.append((mid, code.value))
                if not code.is_failure:
                    self.broker_acks += 1
            if code.is_failure:
                self.errors += 1
                logging.error(
                    json.dumps(dict(event="publish_rejected", code=code.value))
                )

        c.on_disconnect = disconnected
        c.on_publish = published
        c.on_connect = connected
        c.on_message = message

    def start(self):
        props = mqtt.Properties(mqtt.PacketTypes.CONNECT)
        props.SessionExpiryInterval = 30
        options = dict(clean_start=False, properties=props)
        self.client.connect_async(
            os.getenv("PM_HOST", "127.0.0.1"),
            int(os.getenv("PM_PORT", 1883)),
            10,
            **options,
        )
        self.client.loop_start()

    def send(self, topic, data):
        self.attempts += 1
        if not self.client.is_connected():
            return False
        props = mqtt.Properties(mqtt.PacketTypes.PUBLISH)
        props.MessageExpiryInterval = 5
        info = self.client.publish(
            PREFIX + topic,
            json.dumps(data, allow_nan=False),
            CFG["qos"],
            topic == "state",
            properties=props,
        )
        if info.rc:
            return False
        if self.api and topic != "commands/confirm":
            self.pending[info.mid] = (data["inspection_id"], data["action"])
        return True

    def confirmations(self):
        # Drained by the same service lock that calls send, even for early PUBACK.
        while self.receipts:
            mid, code = self.receipts.popleft()
            key = self.pending.pop(mid, None)
            if key:
                yield (*key, code)

    def state(self, status, **info):
        self.send("state", dict(status=status, mode=MODE, time=now(), **info))
