"""Exercise a freshly launched simulation. Requires a local operator credential."""

import time

import rclpy
from e2e import api
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from std_srvs.srv import SetBool
from tf2_ros import Buffer, TransformListener


def check():
    assert api("health")["mode"] == "simulation"
    node = rclpy.create_node("drive_acceptance")
    buf = Buffer()
    listener = TransformListener(buf, node)
    client = node.create_client(SetBool, "/inspection/emergency_stop")
    scans = []
    node.create_subscription(LaserScan, "/scan", scans.append, qos_profile_sensor_data)

    def wait(test, seconds=12):
        until = time.monotonic() + seconds
        while not test():
            if time.monotonic() > until:
                raise TimeoutError("ROS transition")
            rclpy.spin_once(node, timeout_sec=0.05)

    def latch(value):
        f = client.call_async(SetBool.Request(data=value))
        wait(f.done)
        assert f.result().success

    def position():
        return buf.lookup_transform(
            "odom", "base_link", rclpy.time.Time()
        ).transform.translation.x

    wait(
        lambda: (
            scans
            and client.service_is_ready()
            and all(
                buf.can_transform("odom", frame, rclpy.time.Time())
                for frame in ["front_laser", "fl", "fr", "rl", "rr"]
            )
        ),
        30,
    )
    print("laser frame", scans[-1].header.frame_id, flush=True)
    assert scans[-1].header.frame_id == "front_laser"
    wait(lambda: api("health")["robot"] == "emergency_stopped")
    latch(False)
    wait(lambda: api("health")["robot"] == "idle")
    origin = position()
    api("inspections", {"scenario": "normal"})
    wait(lambda: position() > origin + 0.025)
    latch(True)
    wait(lambda: api("health")["robot"] == "emergency_stopped")
    time.sleep(0.6)
    for _ in range(100):
        rclpy.spin_once(node, timeout_sec=0.01)
    stopped = position()
    deadline = time.monotonic() + 0.6
    wait(lambda: time.monotonic() > deadline)
    assert abs(position() - stopped) < 0.015
    wait(lambda: not api("health")["active"])
    latch(False)
    wait(lambda: api("health")["robot"] == "idle")
    print("Odometry before and after latch", origin, stopped)
    listener.unregister()
    node.destroy_node()


if __name__ == "__main__":
    rclpy.init()
    try:
        check()
    finally:
        rclpy.shutdown()
