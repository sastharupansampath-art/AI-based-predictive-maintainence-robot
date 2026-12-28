# 0.1.0 development candidate

- Added versioned contracts, SQLite migration, authenticated Flask APIs, MQTT worker, simulated inspections and alert history.
- Added synthetic anomaly scoring, engineering thresholds and benchmark scripts.
- Added six dashboard views, streaming updates, local deployment supervisor and role separation.
- Added seven ROS packages, a Harmonic station world, ESP32 source and a stationary serial adapter.
- Added reproducible test commands and hardware readiness limits.

## Development hardening

Versioned REST, scoped sessions, optional PostgreSQL, retention, rejection tracking, model artifacts, quality scoring, ROS stop latch, checked serial sequence and diagnostics, mobile dashboard history, soak metrics and a container installation. Original API paths remain. New records use HEALTHY. Serial clients must synchronize with STOP before acquisition.

## H14 · reliability and evaluation

- Fixed gateway interruption outcomes and the distinction between a stop request and worker termination.
- Added schema v3 command outbox, durable gateway duplicate protection, broker and application evidence, manual MQTT API acknowledgement and bounded retries. See [upgrade notes](docs/ARCHITECTURE.md#h14-delivery-protocol) before deploying both processes.
- Replaced forest-only holdout scoring with Engine decisions, quality gates, per-load and per-fault metrics, provenance and hashes. Labelled artifact creation now requires collected provenance.

### PR 3 follow-up

Gateway retries now replay durable events. Matching API confirmation stops periodic replay. MQTT consumers use manual QoS 1 acknowledgement. Collected evaluation requires per-channel sensor identifiers and reports conditional and coverage-adjusted accuracy independently of deployment approval.
