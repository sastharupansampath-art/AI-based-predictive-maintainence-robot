# Integration status after hardening

|Area|Evidence|Remaining validation|
|---|---|---|
|Leases and restart|SQLite and PostgreSQL integration tests, concurrent HTTP regression|Site backup and recovery drill|
|Monitoring|Eight simulation scenarios and browser acceptance|Interactive Windows 11 and site TLS|
|ROS and Gazebo|Hosted bounded Nav2, latch and station exercises on e0a3334|Real station recognition and stopping distance|
|ESP32 and Pi|Firmware build, serial fixtures and pseudo-terminal integration, ARM64 wheel availability|Install on device, measure timing and validate wiring|
|Drive and encoders|Mock and simulation tests|Driver selection, direction sensing, independent cutoff and measured odometry|
|Calibration and AI|Software tests with fixture data|Traceable sensor calibration and labelled machine evaluation|

Check hosted results against the exact commit before deployment. Earlier audits below describe their respective revisions.

# Milestone 0 · Audit of 651a376

The 78 tracked files include the Flask factory, Basic auth, SQLite v1, Paho and Mosquitto, a simulator, synthetic Isolation Forest, six dashboard views, seven Jazzy packages, stationary ESP32 firmware, tests and operating guides. PR 1 merged that tree into main. Local development matches origin/development. Baseline pytest passed 13 tests. Preserve the single service and common contracts.

|Order|Gap and critical risk|Estimated engineering effort|
|---|---|---|
|0|Inventory, regression baseline, plan|2–4 h|
|1|Unversioned API, repeated Basic credentials, no rate limits, audit or PostgreSQL. Duplicate starts after retries and database loss need explicit behavior.|3–5 days|
|2|Reconnect exists. No rejection history or delivery metrics. Silent data loss can look like successful acquisition.|1–2 days|
|3|Startup training only. Synthetic forest recall was 0.2633. Add provenance, reproducible artifacts, quality and explanations.|2–3 days|
|4|Gazebo approach exists. Check frames, stale feedback and independent stop latch. A range return cannot identify a motor.|2–4 days|
|5|Serial CRC exists. Add failure diagnostics, replay checks and bench gates. No safe traction configuration.|2–4 days plus bench|
|6|Last reading may be stale. Show freshness, quality, model and stop state.|1–2 days|
|7|No extended resource evidence. Exercise outages, security and sustained throughput.|1–2 days plus soak|
|8|Check clean installation, remote TLS, deployment and restoration.|1–2 days|

Estimates cover engineering and review, not committed delivery times. Python 3.12, Linux Docker, PlatformIO and the previous build cache are present. The 7.9 GiB disk and Docker vfs layers constrain simultaneous Jazzy and PostgreSQL tests. Windows and Pi compatibility require separate hosts. ROS must use Ubuntu 24.04 and system rclpy. PostgreSQL must stay optional. Existing clients need a migration path for auth and HEALTHY.

Physical hardware NOT VERIFIED. Pi model, board wiring, battery, regulator, driver truth table, stall current and interlocks are unknown. Require bench checks of power, level shifting, sensors, encoder direction, watchdog, emergency cutoff and calibration before any physical driving. Real model acceptance needs labelled running equipment.

## H14 residual risks

The original findings are in H14_FINDINGS.md. Application receipts and SQL outbox rows expose lost starts. A persistent gateway reservation prevents repeated execution at the cost of possible missed work after a crash. Recovery depends on one gateway, protected storage and synchronized clocks. Broker loss may discard uncommitted windows. Confirm outage behavior on the target network. Grouped Engine tests verify decision handling only. Field representativeness, label quality, sensor calibration and physical stops require independent evidence.

## Release review update

Hosted Windows tests now cover native startup and restart. An isolated nginx and Mosquitto test covers temporary trust. PostgreSQL recovery compares restored data and exercises the application. These checks leave site trust, interactive Windows 11, off-site recovery and Pi operation open. Navigation is constrained to a known simulated lane without drift correction or autonomous detours. Hardware safety and model field validation remain separate gates.
