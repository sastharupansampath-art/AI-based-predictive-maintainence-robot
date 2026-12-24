from pm_robot import MODE
from pm_robot.adapters.gateway import Gateway
from pm_robot.adapters.serial_device import Bench

if __name__ == "__main__":
    if MODE != "hardware":
        raise RuntimeError("hardware profile required")
    Gateway(Bench()).serve()
