from pathlib import Path

import xacro
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, TimerAction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    def path(package, file):
        return str(Path(get_package_share_directory("pm_robot_" + package)) / file)

    description = xacro.process_file(
        path("description", "urdf/rover.urdf.xacro"),
        mappings={"controllers": path("control", "config/controllers.yaml")},
    ).toxml()
    clock = {"use_sim_time": True}
    nav = LaunchConfiguration("navigation")
    params = path("bringup", "config/nav.yaml")
    servers = ["map_server", "planner_server", "controller_server"]
    return LaunchDescription(
        [
            DeclareLaunchArgument("navigation", default_value="false"),
            TimerAction(
                period=18.0,
                condition=IfCondition(nav),
                actions=[
                    Node(
                        package="tf2_ros",
                        executable="static_transform_publisher",
                        arguments=["--frame-id", "map", "--child-frame-id", "odom"],
                        parameters=[clock],
                    ),
                    Node(
                        package="nav2_map_server",
                        executable="map_server",
                        name="map_server",
                        parameters=[
                            clock,
                            {"yaml_filename": path("bringup", "config/lab.yaml")},
                        ],
                    ),
                    Node(
                        package="nav2_planner",
                        executable="planner_server",
                        name="planner_server",
                        parameters=[params, clock],
                        output="screen",
                    ),
                    Node(
                        package="nav2_controller",
                        executable="controller_server",
                        name="controller_server",
                        parameters=[params, clock],
                        remappings=[
                            ("cmd_vel", "/inspection/nav_velocity"),
                            ("odom", "/drive/odom"),
                        ],
                        output="screen",
                    ),
                    Node(
                        package="nav2_lifecycle_manager",
                        executable="lifecycle_manager",
                        name="lab_navigation",
                        parameters=[clock, {"autostart": True, "node_names": servers}],
                        output="screen",
                    ),
                ],
            ),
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
                parameters=[
                    clock,
                    {"navigation": ParameterValue(nav, value_type=bool)},
                ],
                output="screen",
            ),
        ]
    )
