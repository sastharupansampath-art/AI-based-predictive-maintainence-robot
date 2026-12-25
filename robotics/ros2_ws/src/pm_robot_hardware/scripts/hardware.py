#!/usr/bin/env python3
import time

import rclpy
from std_msgs.msg import Float64MultiArray, UInt32MultiArray

from pm_robot import CFG, MODE
from pm_robot.adapters.gateway import Gateway
from pm_robot.adapters.serial_device import Bench
from pm_robot.domain.encoder import Wheels

if __name__ == "__main__":
    if MODE != "hardware":
        raise RuntimeError("select hardware profile")
    rclpy.init()
    node = rclpy.create_node("stationary_gateway")
    counts = node.create_publisher(UInt32MultiArray, "/inspection/ticks", 10)
    speeds = node.create_publisher(Float64MultiArray, "/inspection/wheel_speeds", 10)
    config = CFG["encoders"]
    params = {
        k: config[k] for k in ("resolution", "gear_ratio", "radius_m", "max_ticks_s")
    }
    wheels = Wheels(**params) if all(v is not None for v in params.values()) else None

    def feedback(ticks):
        counts.publish(UInt32MultiArray(data=ticks))
        if wheels:
            t = time.monotonic()
            try:
                sample = wheels.update(ticks, t, time.monotonic())
            except ValueError:
                node.get_logger().warning("wheel feedback discontinuity")
                return
            if sample:
                speeds.publish(Float64MultiArray(data=sample["speed_m_s"]))

    board = Bench()
    board.feedback = feedback
    try:
        Gateway(board).serve()
    finally:
        board.port.close()
        node.destroy_node()
        rclpy.try_shutdown()
