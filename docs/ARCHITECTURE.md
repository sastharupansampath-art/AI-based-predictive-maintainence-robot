# ADR 001 · Shared inspection path

Accepted for the December MVP. The original title-only repository imposed no migration conflicts. Windows 11 and Python 3.12 host the local application. Ubuntu 24.04 runs Jazzy and Harmonic. Use the checkout in editable mode because configuration, schemas and dashboard assets live beside the Python package.

One API process owns a Paho worker thread and a watchdog. This avoids synchronizing inspection ownership across processes. Use exactly one gateway per robot. The functional simulator, Gazebo manager and serial gateway implement the same approach and sampling workflow. Configuration selects the mode. Only the ROS manager publishes drive velocity, with ros2_control enforcing a command timeout. No SLAM or navigation dependency.

An operator starts an inspection. Service writes a running row before publishing the command. The gateway validates identity, time, action and mode, and ignores recently seen command IDs. It approaches the station, stops, then collects windows. The API checks each packet, assesses it and stores its result in one database transaction. A non-normal state transition creates an alert. Completion requires the configured sample count. Lost starts time out after 15 seconds, then gaps over four seconds abort acquisition. A restart marks a previously active run interrupted. There is no automatic resumption of motion.

SQLite uses WAL, foreign keys and a schema version in PRAGMA user_version. Version 1 creates inspection, telemetry and alert tables, an active-inspection constraint and per-inspection sequence index. Use SQLite backup while running or stop the API before copying all data. Startup pruning is optional. See [storage and retry leases](DATABASE.md) for schema v2 and PostgreSQL. Archive old runs before long deployments.

## API map

All routes below use /api. Use the /api/v1 prefix for new clients. GET robots and assets return the configured lab identity. GET health returns mode, broker, robot and active ID. GET telemetry, history, assessments, alerts and inspections support id and limit (1–1000, newest first). GET reports/{inspection_id} includes readings and alerts up to 1000 each. GET live streams current health and the latest stored reading every 400 ms. Check its timestamp before treating it as current. Each live connection occupies one Waitress thread. Keep to a few tabs.

POST inspections takes a JSON object with scenario. POST stop requests a software stop. POST alerts/{message_id}/ack records acknowledgement. POST telemetry accepts a complete simulation packet. See AUTHENTICATION.md for credentials and permissions. A 202 identifies an accepted request. A retry can return the original ID without a second dispatch. A 409 indicates busy, offline or idle conflict. A 422 indicates bad or duplicate telemetry.

## Model card

if-synthetic-1 uses 48 Isolation Forest trees, contamination 0.01 and seed 42. It fits 1024 synthetic normal windows on startup. Features in order are acceleration RMS, absolute peak, temperature, current and voltage. Normal means are 0.35, 0.9, 38, 0.8 and 7.4. Standard deviations are 0.05, 0.21, 1, 0.09 and 0.12. The simulator removes the mean of 64 synthetic acceleration points. Firmware uses 24 X-axis samples. Both output RMS and absolute peak. Adjacent valid readings provide per-window deltas.

Missing or invalid inputs yield UNKNOWN. A negative forest score or first threshold yields WATCH. Second thresholds yield ALARM. Engineering limits in config/thresholds.yaml are demonstration values. They are unsuitable as motor protection. Validate on real mounted equipment, stratify by operating load and retrain before field use. No remaining-life prediction or definitive diagnosis.

## Operational checks

GET /api/v1/metrics reports process RSS in bytes, cumulative API CPU seconds, database files including SQLite WAL and shared memory, accepted MQTT readings, message errors and connection count after initial success. PostgreSQL storage belongs to a separate server and its file size is null. GET /api/v1/ready tests a database query, broker connection and heartbeat. Check emergency state separately before starting work. On shutdown the API requests stop and disconnects. The standalone gateway sets the stop event and sends offline state. A crash falls back to the will, stale-state watchdog and controller timeout.

The isolated soak script samples after each inspection. Its API CPU percentage uses one logical core as 100 percent. Memory peaks are sampled, not continuous. Use default SQLite, 100 windows and no other clients sending commands. The independent event counters and unique report IDs check message delivery. The script exits unsuccessfully on a failed inspection, message count mismatch or MQTT rejection.

## Acquisition boundaries

ROS and stationary USB gateways start latched. ROS checks fixed-lane geometry and stopped feedback. USB relies on human station confirmation and a serial probe. Broker availability, gateway heartbeat, serial state and motor assignment have distinct meanings in health. An online gateway alone cannot establish sensor quality. Unverified hardware measurements yield UNKNOWN. See [station checks](ROS.md) and [calibration](CALIBRATION.md).
