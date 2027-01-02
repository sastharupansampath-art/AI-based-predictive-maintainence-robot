# ADR 001 · Shared inspection path

Accepted for the December MVP. The original title-only repository imposed no migration conflicts. Windows 11 and Python 3.12 host the local application. Ubuntu 24.04 runs Jazzy and Harmonic. Use the checkout in editable mode because configuration, schemas and dashboard assets live beside the Python package.

One API process owns a Paho worker thread and a watchdog. This avoids synchronizing inspection ownership across processes. Use exactly one gateway per robot. The functional simulator, Gazebo manager and serial gateway implement the same approach and sampling workflow. Configuration selects the mode. Only the ROS manager publishes drive velocity, with ros2_control enforcing a command timeout. No SLAM or navigation dependency.

An operator starts an inspection. Service writes a running row before publishing the command. The gateway validates identity, time, action and mode, and ignores recently seen command IDs. It approaches the station, stops, then collects windows. The API checks each packet, assesses it and stores its result in one database transaction. A non-normal state transition creates an alert. Completion requires the configured sample count. Unconfirmed starts expire after five seconds. Started inspections allow 15 seconds to first data, then gaps over four seconds abort acquisition. A restart marks a previously active run interrupted. There is no automatic resumption of motion.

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

## H14 delivery protocol

Use one API and one gateway for this robot. Upgrade both together, with the old gateway stopped and no active run. Back up before schema v3. MQTT 5 uses QoS 1 with unchanged ACLs. The optional stop reason extends the command schema. Older gateways reject it, and older APIs do not understand acknowledgement phases. The telemetry schema is unchanged.

```mermaid
flowchart TD
  A[Create inspection ID and action] --> B[Commit running inspection and outbox]
  B --> C[Record attempt]
  C --> D[Local Paho acceptance]
  D --> E[Broker PUBACK and reason code]
  D --> F[Gateway validates and reserves ID]
  F --> G[Received]
  G --> H[Started]
  H --> I[Terminal result]
  I --> J[API checks stored sample count]
  F --> K[Persist rejection or replay saved event]
  J --> M2[Confirm durable receipt to gateway]
  C --> L[No receipt within retry interval]
  L -->|eligible and unexpired| C
  L -->|expired| M[Timeout and scoped stop]
```

The durable key is (inspection_id, action). The payload contains creation time. The outbox stores persistence, latest attempt, local acceptance, latest broker outcome, application receipt, start and terminal evidence. Times reflect API observation and callbacks can arrive out of order. A successful PUBACK can still mean no subscriber. HTTP 202 means durable admission. Read reports/{id} for actual delivery. A stop acknowledgement confirms that the cancellation flag was set. Wait for the inspection result before assuming the worker exited. No software acknowledgement verifies physical stillness.

The API watchdog drains broker receipts every 250 ms. Up to three dispatch attempts use the original payload, with minimum gaps of one and two seconds. A received start suppresses retries. Missing start evidence expires at five seconds. Started work has 15 seconds from admission to deliver data, then four seconds between windows. Disconnection, timeout and API restart close the inspection and queue a scoped stop. Recovery retries unexpired stops only. An operator stop blocks subsequent telemetry and waits up to five seconds for a terminal result. Late packets cannot reopen a closed inspection. Completed with insufficient stored samples becomes incomplete. A stop during offline simulation wins over its 12 second timeout.

### Durable gateway lifecycle and result confirmation

Upgrade API and gateway together with no running job. Retain the gateway SQLite volume (PM_GATEWAY_DB, default gateway.db). Run exactly one gateway and one API per robot. The old seen table remains a fence. An ID from the old journal has no recoverable result and cannot authorize a second start.

The gateway commits received before the receipt, started before the device operation and the terminal event before sending it. Each transition and the latest event share a transaction. A stop arriving before its start fences that inspection. A matching retry replays the latest committed event with its original timestamp, including after confirmation. A changed payload under the same ID and action records a CommandConflict refusal and cannot replace or execute the original. New starts still require fresh validated commands. An expired exact copy can retrieve evidence only.

On startup, unfinished inspections become interrupted and unfinished stop requests become rejected. Original phases remain in transitions. Work never resumes automatically. A terminal write failure latches the gateway. Inspect storage before restarting. No software can reconstruct an outcome lost before commit.

The gateway retries up to ten due terminal events per heartbeat cycle, spacing attempts by roughly two seconds. API processing checks the persisted command digest, stores the immutable event in gateway_results and handles the inspection outcome before sending commands/confirm. A lost confirmation causes another replay and confirmation. The report exposes delivery[].gateway_result. A late result preserves evidence without overwriting an API restart, timeout or incomplete decision. The gateway verifies the matching result ID, command key, digest and outcome before suppressing further periodic retries. Publication or broker PUBACK alone never clears pending results.

### MQTT acknowledgements

Both clients use Paho manual acknowledgements, MQTT 5 QoS 1, stable client IDs and a 30-second session expiry. The gateway commits a reservation or durable rejection before PUBACK. Invalid traffic is recorded without raw payloads. The API commits telemetry or its rejection before PUBACK. A transient storage failure withholds PUBACK. Inspect storage_errors and logs. QoS 0 commands are refused. A reconnect can redeliver unacknowledged messages while broker state and message lifetime permit. Withholding acknowledgement alone does not force an immediate retry. Live publications expire after five seconds. Broker loss can still lose in-flight data. Durable terminal replay is independent of that transport lifetime. Protect journal storage and synchronize clocks. Journal loss or multiple owners invalidate duplicate protection.

## Optional simulation route

In navigation mode the gateway requests a path and follows it through Nav2 actions. Only the guarded lab manager forwards bounded straight-line velocity to the simulated drive. The inspection engine consumes measurements after arrival and rest checks. See [ROS](ROS.md) for localization assumptions and failure recovery.
