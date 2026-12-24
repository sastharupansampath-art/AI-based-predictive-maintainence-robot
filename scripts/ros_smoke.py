"""Run in a sourced Jazzy shell during an isolated Gazebo launch."""

import time

import rclpy
from nav_msgs.msg import Odometry
from pm_robot_interfaces.msg import InspectionState
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan

rclpy.init()
node = rclpy.create_node("inspection_smoke")
messages = {}
for cls, name in [
    (LaserScan, "/scan"),
    (Odometry, "/drive/odom"),
    (InspectionState, "/inspection/state"),
]:
    node.create_subscription(
        cls,
        name,
        lambda msg, k=name: messages.update({k: msg}),
        qos_profile_sensor_data,
    )
deadline = time.monotonic() + 30
while time.monotonic() < deadline and len(messages) < 3:
    rclpy.spin_once(node, timeout_sec=0.5)
assert len(messages) == 3, list(messages)
distance = min(messages["/scan"].ranges)
print(
    "Front range", distance, "Odometry x", messages["/drive/odom"].pose.pose.position.x
)
assert 0 < distance < 6
node.destroy_node()
rclpy.shutdown()
