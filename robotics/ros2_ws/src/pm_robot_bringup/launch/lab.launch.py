from pathlib import Path

import xacro
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import ExecuteProcess, TimerAction
from launch_ros.actions import Node


def generate_launch_description():
    def path(package, file):
        return str(Path(get_package_share_directory("pm_robot_" + package)) / file)

    description = xacro.process_file(
        path("description", "urdf/rover.urdf.xacro"),
        mappings={"controllers": path("control", "config/controllers.yaml")},
    ).toxml()
    clock = {"use_sim_time": True}
    return LaunchDescription(
        [
            ExecuteProcess(
                cmd=[
                    "gz",
                    "sim",
                    "-s",
                    "-r",
                    "--headless-rendering",
                    path("gazebo", "worlds/lab.sdf"),
                ],
                output="screen",
            ),
            Node(
                package="robot_state_publisher",
                executable="robot_state_publisher",
                parameters=[clock, {"robot_description": description}],
            ),
            Node(
                package="ros_gz_sim",
                executable="create",
                arguments=[
                    "-world",
                    "lab",
                    "-topic",
                    "robot_description",
                    "-z",
                    "0.115",
                    "-name",
                    "rover",
                ],
            ),
            Node(
                package="ros_gz_bridge",
                executable="parameter_bridge",
                arguments=[
                    "/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock",
                    "/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan",
                ],
            ),
            TimerAction(
                period=12.0,
                actions=[
                    Node(
                        package="controller_manager",
                        executable="spawner",
                        arguments=[
                            "joint_state_broadcaster",
                            "drive",
                            "--controller-manager-timeout",
                            "90",
                            "--switch-timeout",
                            "30",
                            "--service-call-timeout",
                            "45",
                        ],
                    )
                ],
            ),
            Node(
                package="pm_robot_application",
                executable="application.py",
                parameters=[clock],
                output="screen",
            ),
        ]
    )
