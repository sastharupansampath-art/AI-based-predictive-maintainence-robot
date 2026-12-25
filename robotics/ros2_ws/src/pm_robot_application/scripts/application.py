#!/usr/bin/env python3
import math
import threading
import time

import numpy as np
import rclpy
from geometry_msgs.msg import TwistStamped
from nav_msgs.msg import Odometry
from pm_robot_interfaces.msg import InspectionState
from rclpy.node import Node
from sensor_msgs.msg import LaserScan
from std_srvs.srv import SetBool

from pm_robot import MODE
from pm_robot.adapters.gateway import Gateway
from pm_robot.adapters.motors import GazeboDrive
from pm_robot.adapters.simulation import sample
from pm_robot.domain.station import matches_station


class Manager(Node):
    def __init__(self):
        super().__init__("inspection_manager")
        self.scan_time = self.odom_time = 0
        self.distance = 0.0
        self.rng = np.random.default_rng()
        self.create_subscription(
            LaserScan, "/scan", self.scan, rclpy.qos.qos_profile_sensor_data
        )
        self.create_subscription(Odometry, "/drive/odom", self.odom, 10)
        self.drive = self.create_publisher(TwistStamped, "/drive/cmd_vel", 10)
        self.events = self.create_publisher(InspectionState, "/inspection/state", 10)
        self.xy = (0.0, 0.0)
        self.rest = 0
        self.approach_speed = self.declare_parameter("approach_speed", 0.16).value
        self.target = self.declare_parameter("station_distance", 0.52).value
        if not 0 < self.approach_speed <= 0.16 or not 0.4 <= self.target <= 0.65:
            raise ValueError("outside lab envelope")
        self.gateway = Gateway(self)
        self.motor = GazeboDrive(self.publish_speed, 0.32)
        self.create_service(SetBool, "/inspection/emergency_stop", self.estop)
        self.create_timer(0.2, self.state)
        threading.Thread(target=self.gateway.serve, daemon=True).start()

    def reset_safe(self):
        return self.clearance() >= 0.35

    def estop(self, request, response):
        response.success = self.gateway.latch(request.data)
        if request.data:
            self.speed(0.0)
        response.message = self.gateway.reported
        return response

    def state(self):
        self.events.publish(
            InspectionState(
                inspection_id=self.gateway.active or "",
                state=self.gateway.reported,
                clearance_m=float(self.distance),
            )
        )

    def scan(self, msg):
        self.distance = min((v for v in msg.ranges if math.isfinite(v)), default=0.0)
        self.scan_time = time.monotonic()

    def odom(self, msg):
        self.odom_time = time.monotonic()
        p = msg.pose.pose.position
        self.xy = (p.x, p.y)
        v = msg.twist.twist
        self.rest = (
            self.rest + 1 if abs(v.linear.x) < 0.01 and abs(v.angular.z) < 0.01 else 0
        )

    def clearance(self):
        return (
            self.distance
            if time.monotonic() - min(self.scan_time, self.odom_time) < 0.75
            else 0.0
        )

    def speed(self, value):
        if value:
            self.motor.drive(value, value)
        else:
            self.motor.disable()

    def publish_speed(self, value, angular):

        cmd = TwistStamped()
        cmd.header.stamp = self.get_clock().now().to_msg()
        with self.gateway.interlock:
            cmd.twist.linear.x = (
                0.0
                if self.gateway.stop.is_set() or self.gateway.emergency.is_set()
                else value
            )
            self.drive.publish(cmd)

    def approach(self, stop, fault):
        if not matches_station(*self.xy, self.clearance()):
            return 0.0
        self.motor.reset(clear=True)
        self.motor.enable()
        deadline = time.monotonic() + 10
        try:
            while (
                not stop.wait(0.05)
                and time.monotonic() < deadline
                and self.gateway.bus.client.is_connected()
            ):
                d = self.clearance() if fault != "obstacle" else 0.2
                if not matches_station(*self.xy, d):
                    return 0.0
                if d <= self.target:
                    self.speed(0.0)
                    self.rest = 0
                    for _ in range(40):
                        if stop.wait(0.05):
                            return 0.0
                        if self.rest >= 3 and matches_station(
                            *self.xy, self.clearance()
                        ):
                            return self.clearance()
                    return 0.0
                self.speed(self.approach_speed)
            return 0.0
        finally:
            self.speed(0.0)

    def read(self, i, n, fault):
        if self.rest < 3 or not matches_station(*self.xy, self.clearance()):
            raise ValueError("station lock lost")
        return sample(i, n, fault, self.rng, self.clearance())


if __name__ == "__main__":
    if MODE != "simulation":
        raise RuntimeError("Gazebo requires simulation profile")
    rclpy.init()
    node = Manager()
    try:
        rclpy.spin(node)
    finally:
        node.gateway.stop.set()
