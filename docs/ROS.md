# ROS 2 Jazzy and Gazebo Harmonic

Use Ubuntu 24.04 with ROS 2 Jazzy ros-base installed, Python 3.12 and Docker Compose. Keep all processes on the same Linux host with synchronized UTC clocks. In WSL2 keep the repository on the Linux filesystem. These commands assume a fresh checkout in the current directory.

~~~bash
sudo apt update
sudo apt install python3-venv python3-colcon-common-extensions ros-jazzy-{navigation2,nav2-bringup,ros-gz-sim,ros-gz-bridge,gz-ros2-control,diff-drive-controller,joint-state-broadcaster,xacro,robot-state-publisher}
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python scripts/setup.py  # once, skip if credentials exist
docker compose up -d
set -a; . ./.env; set +a
.venv/bin/python apps/api.py
~~~

Keep the API running. Do not start the functional simulator at the same time. In a second terminal at the checkout root use system ROS and expose the gateway dependencies through PYTHONPATH.

~~~bash
source /opt/ros/jazzy/setup.bash
python3 -m venv .rosenv
.rosenv/bin/pip install --target .rosdeps paho-mqtt jsonschema numpy pyserial pyyaml
export PYTHONPATH="$PWD/src:$PWD/.rosdeps:$PYTHONPATH"
export PM_GATEWAY=$(grep '^PM_GATEWAY=' .env | cut -d= -f2)
cd robotics/ros2_ws
colcon build --parallel-workers 2
source install/setup.bash
LIBGL_ALWAYS_SOFTWARE=1 ros2 launch pm_robot_bringup lab.launch.py
~~~

Wait for both controllers to activate. In a third terminal from the project root run the following.

~~~bash
source /opt/ros/jazzy/setup.bash
source robotics/ros2_ws/install/setup.bash
python3 scripts/ros_smoke.py
set -a; . ./.env; set +a
python3 scripts/ros_interlock.py  # fresh lab only, commands simulated movement
.venv/bin/python scripts/e2e.py normal obstacle overheating
python3 scripts/ros_smoke.py
~~~

The launch spawns a four-wheel rover facing a stationary box representing the test motor. /scan and /clock arrive over ros_gz_bridge. The manager requires fresh odometry and a forward scan before commanding 0.16 m/s. It approaches until the nearest return is within 0.52 m. Clearance below 0.35 m blocks sampling. Any object can produce a return. The manager cannot identify the station visually. A 350 ms drive timeout brakes stale commands. Restart Gazebo to reset position between movement demos. Subsequent inspections at the station sample in place. The obstacle scenario forces 0.2 m clearance for testing. The separate obstacle crate is off the straight route. No autonomous route planning or physical driving is implied.

## Inspection interfaces

|ROS interface|Contract and behavior|
|---|---|
|/clock|rosgraph_msgs/Clock via ros_gz_bridge from Harmonic|
|/scan|sensor_msgs/LaserScan, front_laser, 31 forward samples at 15 Hz, 0.03–6 m|
|/drive/cmd_vel|geometry_msgs/TwistStamped, linear x, zero on approach exit or latch|
|/drive/odom|nav_msgs/Odometry, wheel position feedback at 30 Hz, odom to base_link|
|/joint_states|sensor_msgs/JointState from joint_state_broadcaster for fl, fr, rl, rr|
|/tf and /tf_static|Controller odometry plus robot_state_publisher wheel and fixed laser transforms|
|/robot_description|std_msgs/String for spawn and state publishing|
|/inspection/state|pm_robot_interfaces/InspectionState at 5 Hz with ID, clearance in metres and workflow status|
|/inspection/emergency_stop|std_srvs/SetBool true latches zero command and cancels work. False resets only while idle. A new inspection is required.|
|/controller_manager/list_controllers|controller_manager_msgs/srv/ListControllers for drive and broadcaster readiness|

No custom actions. The manager runs with use_sim_time and checks arrival age using the host monotonic clock. Feedback older than 750 ms blocks approach. Four simulated encoder position interfaces feed diff_drive_controller. Wheel radius 0.065 m and separation 0.32 m are simulation values only. See pm_robot_control/config/controllers.yaml for 50 Hz update and 350 ms timeout. Xacro controllers selects that parameter file.

On a freshly launched simulation with active controllers, source the environments and run python3 scripts/ros_interlock.py with PM_OPERATOR supplied. This commands actual simulated movement. The ROS stop is a software latch active on startup and cleared only by deliberate reset. Use only on an isolated trusted ROS network. It cannot replace a hardwired power cut.

## Updated station gate

The lab starts latched. After verifying the scene call ros2 service call /inspection/emergency_stop std_srvs/srv/SetBool "{data: false}" or run scripts/ros_interlock.py first on a fresh launch. In the fixed simulated lane, compare forward lidar distance plus odometry x against the station face relative to the initial laser (0.89 m). Reject lateral or range mismatch of 0.09 m or more. Require three stopped feedback frames before sampling. Parameters approach_speed and station_distance default to 0.16 m/s and 0.52 m in simulation. This geometry check cannot distinguish a lookalike object at the same position. No perception-based identity claim is made. On the stationary Pi a human must inspect the asset identifier and docking position before clearing the latch. Never infer physical station identity from range alone.
Allow simulator startup before controller spawning. The smoke check waits up to 75 seconds for all three ROS topics. Runtime velocity timeout remains 350 ms.

## Surveyed lane navigation

Use `ros2 launch pm_robot_bringup lab.launch.py navigation:=true` instead of the default approach launch. The surveyed map and identity map to odom transform assume the exact fresh Gazebo spawn. Wheel odometry tracks progress without drift correction. The narrow forward scan and short straight lane cannot support reliable global relocalization. Restart from spawn after displacement.

Navfn A* plans to (0.37, 0) via ComputePathToPose. Regulated Pure Pursuit executes FollowPath with obstacle and inflation layers. Only forward speed from /inspection/nav_velocity can reach the guarded drive. Off-lane plans, stale data, unexpected clearance, the software latch or a ten-second deadline stop the approach. Remove hazards, restore feedback and deliberately retry from a valid pose. No autonomous detour, reverse or spin is allowed. At the waypoint the manager rechecks clearance and three stopped frames before sampling.

For separate experimental mapping, launch the default world without Nav2, install ros-jazzy-slam-toolbox and run `ros2 launch slam_toolbox online_async_launch.py use_sim_time:=true`. Check scan and odom transforms in RViz, record the guarded simulated pass and inspect coverage. Save with `ros2 run nav2_map_server map_saver_cli -f /tmp/lab-survey`. Reject sparse or misaligned output. This unverified experiment cannot replace the surveyed map without a new localization and safety review.
