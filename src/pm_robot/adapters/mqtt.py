import json
import logging
import os

import paho.mqtt.client as mqtt

from pm_robot import CFG, MODE, now

PREFIX = "pm/v1/lab/rover/"


class Bus:
    def __init__(self, user, topics, handler):
        self.client = c = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5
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
                client.subscribe([(PREFIX + t, CFG["qos"]) for t in topics])

        def message(client, userdata, msg):
            try:
                topic = msg.topic.removeprefix(PREFIX)
                if msg.retain and topic != "state":
                    return
                data = json.loads(msg.payload)
                if not isinstance(data, dict):
                    raise ValueError
                handler(topic, data)
            except Exception as e:
                logging.warning(
                    json.dumps(dict(event="message_rejected", error=type(e).__name__))
                )

        c.on_connect = connected
        c.on_message = message

    def start(self):
        self.client.connect_async(
            os.getenv("PM_HOST", "127.0.0.1"), int(os.getenv("PM_PORT", 1883)), 10
        )
        self.client.loop_start()

    def send(self, topic, data):
        if not self.client.is_connected():
            return False
        props = mqtt.Properties(mqtt.PacketTypes.PUBLISH)
        props.MessageExpiryInterval = 5
        return (
            self.client.publish(
                PREFIX + topic,
                json.dumps(data, allow_nan=False),
                CFG["qos"],
                topic == "state",
                properties=props,
            ).rc
            == 0
        )

    def state(self, status):
        self.send("state", dict(status=status, mode=MODE, time=now()))
