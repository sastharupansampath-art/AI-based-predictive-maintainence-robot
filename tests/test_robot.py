from xml.etree import ElementTree

import xacro
import yaml

from pm_robot import ROOT


def test_drive_contract():
    src = ROOT / "robotics/ros2_ws/src"
    model = xacro.process_file(str(src / "pm_robot_description/urdf/rover.urdf.xacro"))
    robot = ElementTree.fromstring(model.toxml())
    joints = {
        j.attrib["name"]
        for j in robot.findall("joint")
        if j.attrib["type"] == "continuous"
    }
    actuators = {j.attrib["name"] for j in robot.findall("ros2_control/joint")}
    config = yaml.safe_load(
        (src / "pm_robot_control/config/controllers.yaml").read_text()
    )["drive"]["ros__parameters"]
    assert len(joints) == 4
    assert (
        joints
        == actuators
        == set(config["left_wheel_names"] + config["right_wheel_names"])
    )
    assert config["cmd_vel_timeout"] < 0.5
    assert robot.find("gazebo/sensor/topic").text == "/scan"
    assert (
        ElementTree.parse(src / "pm_robot_gazebo/worlds/lab.sdf").find(
            "world/model[@name='motor_station']"
        )
        is not None
    )
