#!/bin/bash
set -eo pipefail
source /opt/ros/jazzy/setup.bash
/usr/bin/python3 -m venv --system-site-packages .rosenv
.rosenv/bin/pip install -c deploy/constraints.txt -e .
.rosenv/bin/pip install -c deploy/constraints.txt --target .rosdeps paho-mqtt jsonschema pyserial numpy pyyaml
.rosenv/bin/python scripts/setup.py
docker compose up -d
set -a
source .env
set +a
.rosenv/bin/python apps/api.py &
export PYTHONPATH="$PWD/src:$PWD/.rosdeps:$PYTHONPATH"
pushd robotics/ros2_ws
colcon build --parallel-workers 2
source install/setup.bash
LIBGL_ALWAYS_SOFTWARE=1 ros2 launch pm_robot_bringup lab.launch.py navigation:=true &
popd
for n in {1..60}; do
  if curl -fsS -u "operator:$PM_OPERATOR" http://127.0.0.1:8080/api/v1/ready; then break; fi
  sleep 2
done
/usr/bin/python3 scripts/ros_smoke.py
for server in map_server planner_server controller_server; do
  for n in {1..20}; do
    if timeout 5 ros2 lifecycle get /$server 2>/dev/null | grep -q '^active '; then break; fi
    sleep 1
  done
  timeout 8 ros2 lifecycle get /$server | grep '^active '
done
/usr/bin/python3 scripts/ros_interlock.py
.rosenv/bin/python scripts/e2e.py obstacle normal overheating
