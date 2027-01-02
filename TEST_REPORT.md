# Verification log
Core 2 tests passed after fixing wrong-mode fixture to use valid hardware enum.
9 pytest tests passed including API role checks and assessment scenarios.
Mosquitto integration passed all eight scripts/e2e.py scenarios. Chromium passed start, stop and six routes.
Ubuntu 24.04 ROS Jazzy Colcon built seven packages. Imported the generated InspectionState.
Serial CRC, version, framing and reply correlation included in 10 passing Pytests.
Broker restart during acquisition recorded disconnected, then 100 fresh readings after automatic recovery. See scripts/recovery.py.

## Jazzy on Ubuntu 24.04.5 with Gazebo Sim 8.16.0

- Colcon built seven packages. Colcon test discovered zero registered tests. The runtime checks below ran separately.
- Headless Harmonic loaded the rover. Controller manager listed drive and joint_state_broadcaster active. The optional ros2 control CLI was unavailable, so the check used the list_controllers service.
- scripts/ros_smoke.py received front lidar, wheel odometry and InspectionState. Before approach range was 0.890 m and odometry x approximately 0. After approach range was 0.506 m and x was 0.384 m.
- scripts/e2e.py normal obstacle overheating against the ROS manager and real Mosquitto produced completed 100, blocked 0, completed 100. Obstacle was injected in software. The station approach used simulated lidar. Motor sensor readings remained synthetic.
- KDL warned about root link inertia. Controllers loaded and the simulation moved. The disposable ROS test container was removed afterward to free build space.

## Firmware and security

The first ESP32 compilation failed on an ArduinoJson member comparison. Explicit version type validation fixed it. PlatformIO espressif32 6.9.0, esp32dev Arduino build succeeded. The linker reported 22,604 bytes RAM and 312,349 bytes flash. No device was flashed or electrically tested. The preliminary latest-platform dependency install exhausted disk, so the working project pins the tested release.

scripts/check_acl.py confirmed MQTT reason 135 (Not authorized) when the API user attempted to publish to the gateway telemetry topic. The browser and broker use different credentials. No secrets are tracked.

## Final local checks

- Python 3.12.14 on Linux, 13 Pytest tests passed. Ruff and pip check passed. Includes drivetrain interface consistency, v1 quality, order and duplicate handling, role restrictions, persistence, assessment and serial integrity.
- Demo supervisor tested using an editable installation. Six consecutive simulated inspections completed in 66.6 seconds with 600 total telemetry records. This short run does not establish multi-hour reliability.
- Windows 11, the GitHub-hosted PR workflow, real electrical sensing and motor movement were not verified. No industrial certification or accuracy claim.

## Engineering follow-up

- M0 baseline 13 passed on Linux.
- M1 17 passed including live PostgreSQL, SQLite migration and recovery, bearer revocation, rate limit and role tests.
- M2 18 tests passed. Real Mosquitto restart interrupted the active run, then 100 messages completed.
- M3 20 passed including ingestion, provenance and digest checks. Repeated synthetic benchmark and trained a standalone artifact.
- M4 21 pytest checks, seven Colcon builds. Jazzy interlock held at 0.0288 m and reset. TF resolved odom to all wheels and front_laser. Real Gazebo run normal 100, injected obstacle blocked, overheating 100. Final simulated x 0.381 m, range 0.509 m.
- M5 ESP32 Arduino build passed, flash 312665 bytes and RAM 22612 bytes. Pseudo-terminal unplug exposed termios failure, now normalized. 22 tests passed. Physical hardware NOT VERIFIED.
- M6 22 tests and Chromium six-view mobile-width verification passed. 26 DOM changes measured at 215 ms p95.
- M7 25 tests passed including database failure recovery, redaction, stale heartbeat and retention. A separate 7200-second run started. See final evidence below.

### Deployment evidence

- Fresh Linux checkout using deploy/install.sh and Python 3.12 passed 25 tests and skipped the optional PostgreSQL test. The full test environment ran all 26 against a local PostgreSQL server and SQLite. Ruff passed.
- Docker build failed to validate the environment proxy certificate initially. With the trusted bundle supplied as a temporary BuildKit secret, the clean image built successfully. The API ran as UID 10001 and the application directory excluded .env and the broker credential file. Isolated Compose on loopback port 8088 ran all eight scenarios and Chromium start/stop with all six views. Compose services were then shut down.
- A disposable Mosquitto listener negotiated TLS 1.3 and authenticated the API account. Default untrusted verification rejected the test certificate. No remote proxy or site certificate was installed.
- An online SQLite snapshot and a restore to a fresh file passed integrity and foreign-key checks with 22 matching inspection records. Do not infer PostgreSQL disaster recovery from this SQLite test.
- Windows, Raspberry Pi, actual wiring, battery, driver, encoder direction, physical emergency stop and real motor data remain NOT VERIFIED.
- M8 clean install and isolated Compose checks documented above. Physical hardware NOT VERIFIED.

### Extended simulation acceptance

The two-hour run finished in 7,205.63 seconds. All 652 progress records matched the expected cumulative delivery count and reported zero failed inspections, MQTT errors or reconnects. A separate read-only SQLite check found 65,200 distinct message IDs, exactly 100 sequence numbers from 0 to 99 per inspection, 163 completed runs per scenario and no rejected rows. SQLite integrity_check returned ok and foreign_key_check returned no rows. API and simulator error logs were empty during acquisition. See PERFORMANCE_REPORT.md for resource measurements. Physical hardware remains NOT VERIFIED.
- H01 Both engines reproduced abandoned pending status, not nested lock. Tested concurrent requests, rollback, failures and restart. Full local pytest suite and Ruff passed.
- H02 Workflow YAML and ROS shell syntax validated locally. Hosted results tracked separately. Full local pytest suite and Ruff passed.
- H03 Cross-downloaded five ARM-compatible dependencies and ran x86 dependency smoke. Pi and actual units NOT VERIFIED. Full local pytest suite and Ruff passed.
- H04 ESP32 compilation and synthetic propagation tests. Timing and sensor calibration NOT VERIFIED. Full local pytest suite and Ruff passed.
- H05 Mock sequence, CRC, timeout, directions and Gazebo conversion tested without traction. Full local pytest suite and Ruff passed.
- H06 Synthetic unsigned wheel tests passed. Physical direction and geometry are unknown. Full local pytest suite and Ruff passed.
- H07 Startup, lost MQTT, unsafe reset and stop retention tested. Hardware cutoff NOT VERIFIED. Full local pytest suite and Ruff passed.
- H08 Synthetic station tests cover wrong range, lateral offset and obstacle. Gazebo checks delegated to hosted workflow. Full local pytest suite and Ruff passed.
- Hosted 82f4375 failed at five-second controller switch. Delayed spawn and extended startup bounds only. Full local pytest suite and Ruff passed.
- H09 Synthetic split, duplicate rejection and uncalibrated UNKNOWN tested. No field accuracy claim. Full local pytest suite and Ruff passed.
- H10 Reference residual and timing fixture, invalid bounds and fail-closed assessment tested. Field coefficients unavailable. Full local pytest suite and Ruff passed.
- H11 Chromium controls and six mobile-width views passed. Full local pytest suite and Ruff passed.

### Hosted controller investigation

The first hosted run on 82f4375 failed to activate joint_state_broadcaster before its five-second timeout. On 08b1d73 all five jobs passed in [run 51738163425](https://github.com/sastharupansampath-art/AI-based-predictive-maintainence-robot/actions/runs/51738163425). The ROS log confirmed seven built packages, front_laser, interlock odometry from approximately zero to 0.032 m, normal 100, obstacle blocked 0 and overheating 100. These are simulated measurements. A later revision must be checked by its own SHA.
- H12 All 39 local tests passed. Fixed relative report URL in browser check. All eight scenarios, alert acknowledgement, report, six views and recovery passed. Late results after intentional stops were rejected. Full local pytest suite and Ruff passed.
- H13 Parsed OpenAPI YAML and reviewed the demo and bench procedures. Verify hosted jobs against the release SHA in Actions. Hardware tests remain outstanding. Full local pytest suite and Ruff passed.

## H14 software evidence

Baseline 3e1c888 passed 37 tests with two optional skips and 39 with PM_TEST_PG. With the same disposable PostgreSQL server, pytest -q passed 49 after gateway changes, 50 after transport changes, 54 after persistence, 62 after Engine evaluation and 64 at 15dcecbffd8ff5244cb69ea45abe762e42d71337. Ruff passed. A constant-feature test failed to elicit both triggers. The corrected seeded fixture varies healthy inputs and preserves the joint-trigger assertion.

Run ruff check src apps scripts tests robotics/ros2_ws/src and pytest -q. Use bash scripts/acceptance.sh for the isolated local demo. Mosquitto denied the forbidden publication. All eight scenarios passed including obstacle blocked and offline timeout. Chromium verified six views, stop, report and alarm acknowledgement. Broker interruption yielded disconnected and recovery delivered 100 readings. Local pio run -d firmware/esp32 compiled the stationary target. Physical testing remains open.

Hosted verification uses .github/workflows/verify.yml on the exact PR head. Check simulation, PostgreSQL, Docker build and readiness, firmware and Jazzy/Harmonic jobs separately. ROS is unavailable in the local workspace. Compare run SHA to PR head before relying on results.

## H14 follow-up on PR 3

Starting point 54bcb9b. The PostgreSQL-enabled pytest run passed 75 tests in 12.05 seconds including the existing 64, ten journal cases and one collected-format candidate regression. Ruff lint and formatting passed for the project paths. No static type checker is configured. PlatformIO compiled the ESP32 target. These results cover software only.

- python scripts/check_redelivery.py used a disposable authenticated Mosquitto container. Injecting failed reservation and a lost consumer PUBACK produced two real QoS 1 DUP redeliveries of one start, one execution and the original blocked result. Two subsequent latched commands were durably rejected. Expected error logs correspond to those injections.
- bash scripts/acceptance.sh passed eight scenarios, broker ACL, Chromium start/stop, six views, alarm, report, acknowledgement and broker recovery. Immediate shutdown left one confirmation pending. A fresh API and gateway then reached 13 of 13 confirmed journal entries. A second scripts/recovery.py run checked both confirmations explicitly and passed with disconnected followed by 100 readings.
- pytest -q tests/test_journal.py tests/test_training.py passed 24 tests. Generated collected-format inputs scored a v2 candidate against an unchanged v1 calibration fixture. Of 40 eligible held-out rows, 36 received decisions and four abstained. Full abstention initially triggered an empty confusion-matrix exception. Regression now checks null conditional accuracy and zero adjusted accuracy. No measured motor dataset was used.

Use the hosted run matching the PR head for Docker readiness, ROS and final integration evidence. Physical hardware validation remains outstanding.

## Software release review evidence

[Run 53174244654](https://github.com/sastharupansampath-art/AI-based-predictive-maintainence-robot/actions/runs/53174244654) on f74425b7eb067bf9b7aec1b29b650fef42deda66 passed six jobs. Linux 80 passed and 4 skipped, Windows 79 passed and 5 skipped plus native restart, PostgreSQL 46 passed and restore compared 100 readings, one alert and delivery evidence. Docker readiness, temporary TLS, broker recovery and firmware compile with four serial tests passed. Seven Jazzy packages built. Gazebo recorded Nav2 route acceptance, latch interruption, blocked inspection with zero readings, FollowPath success and two 100-window inspections.

On da9ead35001780b29caa0d55164169556155c97d local Linux with disposable PostgreSQL passed 85 tests, Ruff and pip check. ESP32 compiled. Clean archive acceptance passed all eight scenarios, ACL, redelivery, Chromium start/stop, report, alert acknowledgement, six views and broker restart. A 404 and rejected-message warnings occurred during the browser run without a failed assertion. These are revision-specific software results. Require a fresh run on every later SHA. No physical checks performed.

## PR 5 integration review

On e0a3334, an isolated Chromium run with a normal inspection followed by a stop during sampling reproduced /favicon.ico returning 404 and six ValueError rejections from the service stopping guard. The dashboard now declares an SVG icon and browser acceptance checks for missing resources. The guard still rejects and records in-flight samples. Its specific reason is TelemetryDuringStop. The archival regression verifies that opening for maintenance preserves unfinished jobs. See the [PR checks](https://github.com/sastharupansampath-art/AI-based-predictive-maintainence-robot/pull/5/checks) for results on the latest head.
