#!/usr/bin/env python3
from pm_robot import MODE
from pm_robot.adapters.gateway import Gateway
from pm_robot.adapters.serial_device import Bench

if __name__ == "__main__":
    if MODE != "hardware":
        raise RuntimeError("select hardware profile")
    Gateway(Bench()).serve()
