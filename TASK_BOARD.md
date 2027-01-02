# Release review

The active checklist is in RELEASE_CHECKLIST.md. Earlier milestone entries record historical results, including the former five-job workflow. Current verification requires six jobs on the same head commit.

# Delivery order
- [x] Contracts, SQLite and simulation
- [x] Assessment, Flask, MQTT and dashboard inspection
- [x] ROS Jazzy and Harmonic integration
- [x] ESP32 and gateway
- [x] Reliability, deployment and handoff

## Open validation

- [ ] Smoke-test a clean Windows 11 installation.
- [ ] In January, identify Pi and motor/driver ratings, verify power, grounding and independent emergency stop. Check the serial protocol against a disconnected ESP32 and validate sensor calibration.
- [ ] Before powered tests, implement and validate the selected driver enable logic, physical interlocks, encoder direction and motor cutoff on loss of serial communication.
- [ ] Collect labelled motor data under multiple loads. Establish acceptable error rates and replace the synthetic baseline before real maintenance decisions.

## Engineering follow-up

- [x] M0 Audit the existing simulation candidate
- [x] M1 Add session security, v1 endpoints and transactional PostgreSQL support
- [x] M2 Track dead letters and disconnects, abort stale inspections
- [x] M3 Separate training and scoring with verified artifacts and quality metadata
- [x] M4 Add ROS emergency interlock and validate feedback transforms in Harmonic
- [x] M5 Enforce serial sequencing, diagnostics and timeout resynchronization
- [x] M6 Surface live status, historical assessments, quality and provenance
- [x] M7 Instrument sustained load, shutdown and recovery checks
- [x] M8 Add tested Linux and Docker installs, backup tooling and platform runbooks
- [x] Two-hour SQLite simulation soak, message accounting, resource review and database integrity checks
- [x] H01 Recover inspection reservations without repeating commands
- [x] H02 Verify development revisions with five independent CI jobs
- [x] H03 Prepare unprivileged ARM64 deployment profiles and smoke checks
- [x] H04 Propagate timed sensor diagnostics and remove provisional traction outputs
- [x] H05 Add fail-closed mock and Gazebo drive contracts
- [x] H06 Add uncalibrated wheel feedback and wrap-safe rotation processing
- [x] H07 Latch device gateways on boot and gate deliberate reset on feedback
- [x] H08 Verify lab station geometry and stopped wheel feedback before acquisition
- [x] H08 Allow controller startup after headless Gazebo initialization
- [x] H09 Evaluate labelled datasets using disjoint machine or run groups
- [x] H10 Trace raw and corrected channels to explicit calibration records
- [x] H11 Distinguish gateway, board, latch and sensor state on the dashboard
- [x] H12 Exercise restart, serial faults and integrated browser acceptance
- [x] H13 Document release evidence and physical acceptance gates

## H14
- [x] Test interruptions, late messages, restart fences, delivery stages and expiry.
- [x] Verify grouped Engine evaluation and hardware eligibility with fixtures.
- [ ] Validate on isolated target hardware, measure recovery and collect independently labelled runs.

## Release review

- [x] Add six CI jobs, Windows installer, TLS drill, PostgreSQL restore, safe offline archival and model evidence checks.
- [x] Implement bounded simulation navigation and a repeatable Gazebo gate.
- [ ] Verify final PR head, review and merge to main, then reconcile development by PR.
- [ ] Validate site deployment and hardware independently before any physical operation.
