# AI-based-predictive-maintainence-robot

## Predictive maintenance inspection lab

A single-robot research prototype for synthetic motor inspections. The default demo uses a kinematic rover, simulated sensors, a real Mosquitto broker, Flask, SQLite, scikit-learn and a live dashboard. [Gazebo](docs/ROS.md) adds simulated wheel physics, range sensing and odometry. The [hardware gateway](docs/HARDWARE.md) is stationary and requires bench verification.

Use `main` for integrated releases. To reproduce PR #5 before merge, run `git fetch origin` then `git switch --detach origin/codex/software-release-readiness` in a clean clone. Check the [release gates](RELEASE_CHECKLIST.md) against the exact revision. The optional [Nav2 lane](docs/ROS.md) uses known-start simulated odometry and stops for obstacles. It cannot explore unknown rooms.

### Quick start on Windows 11

Install Git, Python 3.12 and Docker Desktop with Linux containers. Start Docker Desktop. From PowerShell in the project directory run the following.

~~~powershell
.\deploy\install.ps1
.\.venv\Scripts\python.exe scripts\demo.py
~~~

### Quick start on Linux

Use Python 3.12, Git and Docker with the Compose plugin. From the selected checkout run the following.

~~~bash
sh deploy/install.sh
source .venv/bin/activate
python scripts/demo.py
~~~

First launch creates local credentials in .env and a broker password file. Open http://127.0.0.1:8080 in a private window. Use username operator with the PM_OPERATOR value from .env. For read-only access use viewer and PM_VIEWER. Keep the credentials local. The demo binds to loopback and requires ports 8080 and 1883.

1. Wait for MQTT online and Rover idle. Start normal operation. After approach the gateway produces 100 windows in about ten seconds.
2. Select overheating and start another inspection. Review the assessment, acknowledge the alarm in Alerts and download a JSON report from Reports.
3. Try obstacle and telemetry loss. Expect a blocked inspection and a timeout respectively. The last assessment keeps its original timestamp. Check the job status before interpreting it.
4. Stop the supervisor with Ctrl+C and run docker compose down. The local database persists.

### Verification

~~~bash
ruff check src apps scripts tests robotics/ros2_ws/src
pytest -q
python scripts/benchmark.py
python -m pip install platformio
pio run -d firmware/esp32
~~~

With the demo running, use another activated Bash terminal. Run each test alone. The recovery test deliberately stops this checkout's broker. Browser checks require playwright and a Chromium executable (set CHROME if needed). Run browser checks after at least one inspection.

~~~bash
set -a; . ./.env; set +a
python scripts/check_acl.py
python scripts/e2e.py
python scripts/recovery.py
python -m pip install playwright
python scripts/browser.py
python scripts/latency.py
python scripts/soak.py --seconds 7200
~~~

### Reference

- [Design, API and model](docs/ARCHITECTURE.md) · [Authentication](docs/AUTHENTICATION.md) · [Wire formats](contracts/README.md)
- [Jazzy deployment](docs/ROS.md) · [ESP32 checklist](docs/HARDWARE.md)
- [Status](PROJECT_STATUS.md) · [Board](TASK_BOARD.md) · [Tests](TEST_REPORT.md) · [Performance](PERFORMANCE_REPORT.md)

The model flags unusual windows against a synthetic baseline. It cannot establish fault cause, remaining life or safe operating limits.

### Dashboard data freshness

The dashboard uses /api/v1. The original routes still accept the same login. New readings show HEALTHY where older reports show NORMAL. Motor condition shows model version, source, valid-signal percentage and reading time. Live requires the current inspection ID, a connected sampling robot and an event younger than four seconds. A disconnected stream shows UNKNOWN. History lists the latest 100 assessments in the selected series. Emergency stopped requires a ROS reset, not a new start request.

### Engineering update

- [Gap analysis](GAP_ANALYSIS.md) and [deployment runbook](docs/DEPLOYMENT.md)
- [OpenAPI v1](docs/openapi.yaml), [session security](docs/AUTHENTICATION.md) and [database recovery](docs/DATABASE.md)
- [Training, ingestion and replacement](docs/TRAINING.md)

Use scripts/soak.py on a dedicated default SQLite simulation. PM_TEST_PG may point to an isolated PostgreSQL test database with the postgres extra installed. Never aim tests at operating equipment. New versions of the host and firmware must be installed together for serial sequence synchronization.

The Robot view distinguishes a gateway reporting PM_GATEWAY_KIND=pi from an ESP32 reply observed within two seconds. Stale or unconfirmed serial status never implies a live board. Unassigned means no physical drive interface is compiled. Signal diagnostics show source, age, calibration, encoder counts, timing and serial errors where supplied. A software latch indicator cannot measure a physical emergency circuit.

## Integration handover

Start with the [isolated demo and acceptance checklist](docs/ACCEPTANCE.md). For simulated motion use the [Jazzy lab](docs/ROS.md) including its deliberate latch reset. Compare the [test history](TEST_REPORT.md) with the [Actions run](https://github.com/sastharupansampath-art/AI-based-predictive-maintainence-robot/actions) for the exact development commit.

Before connecting equipment review [Pi deployment](docs/PI.md), [ESP32 protocol](docs/ESP32.md), [drive interfaces](docs/MOTORS.md), [encoders](docs/ENCODERS.md), [independent cutoff](docs/SAFETY.md) and [sensor calibration](docs/CALIBRATION.md). Keep traction disconnected. Physical acceptance remains open.
