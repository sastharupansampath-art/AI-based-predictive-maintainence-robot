"""Verify that the local API client cannot publish gateway telemetry."""

import os
import threading

import paho.mqtt.client as mqtt

result = []
done = threading.Event()


def callback(client, userdata, mid, reason, props):
    result.append(reason.value)
    done.set()


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5)
client.username_pw_set("api", os.environ["PM_API"])
client.on_publish = callback
client.connect("127.0.0.1", 1883)
client.loop_start()
try:
    client.publish("pm/v1/lab/rover/telemetry", "{}", qos=1)
    assert done.wait(5) and result == [135], result
    print("MQTT 5 rejected forbidden publish with Not authorized")
finally:
    client.disconnect()
    client.loop_stop()
