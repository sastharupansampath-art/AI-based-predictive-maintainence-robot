# ROS 2 Jazzy and Gazebo Harmonic

Use Ubuntu 24.04 with ROS 2 Jazzy ros-base installed, Python 3.12 and Docker Compose. Keep all processes on the same Linux host with synchronized UTC clocks. In WSL2 keep the repository on the Linux filesystem. These commands assume a fresh checkout in the current directory.

~~~bash
sudo apt update
sudo apt install python3-venv python3-colcon-common-extensions ros-jazzy-{ros-gz-sim,ros-gz-bridge,gz-ros2-control,diff-drive-controller,joint-state-broadcaster,xacro,robot-state-publisher}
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
.venv/bin/python scripts/e2e.py normal obstacle overheating
python3 scripts/ros_smoke.py
~~~

The launch spawns a four-wheel rover facing a stationary box representing the test motor. /scan and /clock arrive over ros_gz_bridge. The manager requires fresh odometry and a forward scan before commanding 0.16 m/s. It approaches until the nearest return is within 0.52 m. Clearance below 0.35 m blocks sampling. Any object can produce a return. The manager cannot identify the station visually. A 350 ms drive timeout brakes stale commands. Restart Gazebo to reset position between movement demos. Subsequent inspections at the station sample in place. The obstacle scenario forces 0.2 m clearance for testing. The separate obstacle crate is off the straight route. No autonomous route planning or physical driving is implied.
