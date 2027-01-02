# Acceptance procedure

## Reproducible isolated demonstration

In a clean checkout of the exact release or PR commit on Linux install the dev extra and playwright. Set CHROME to a local Chromium executable, default /usr/bin/chromium. Start Docker. With ports 1883 and 8080 free and no other gateway attached, run bash scripts/acceptance.sh. The script creates local credentials if absent. It deliberately interrupts only the checkout's demo broker and stops the demo on exit. Do not run against real equipment.

1. Verify ready, the MQTT ACL and an idle rover. Start normal. Expect simulated approach and stop, 100 unique readings and a stored report.
2. Inspect overheat, load, vibration, missing and invalid inputs. Verify condition, reason, signal quality, model version and alerts. Obstacle must block collection. Telemetry loss must time out.
3. Confirm Chromium can stop an inspection, display a live overheat alarm, retrieve the completed report, acknowledge an alert and render all views at mobile width.
4. Disconnect the broker during acquisition. Expect offline and a terminated inspection. Reconnect and verify a fresh successful 100-window job. No duplicate command replay.
5. Run pytest with PM_TEST_PG pointing at a dedicated database. Review pseudo-terminal, simulated board reset, concurrent HTTP, rollback, freshness and restart tests. Run scripts/ci_ros.sh only on an isolated Jazzy host with prerequisites from the workflow and no existing credentials. Record Git SHA and logs. For a manual presentation use scripts/demo.py and the same dashboard sequence, without automatic shutdown.

## Physical bench record · NOT VERIFIED

Use one signed record per check with date, tester, board and wiring revisions, firmware and software SHA, reference instrument, predefined acceptance limit, measured result and evidence link. No check below has passed without physical evidence.

- [ ] Power off, review schematics and isolation, fuse and independent stop. Test supply stability, brownouts and resets with a protected load. Record peak currents and rail minimums.
- [ ] Verify USB framing and STOP synchronization. Remove sensors one at a time and confirm masks, quality, range timeout and no stale substitution. Measure IMU conversion rate and jitter independently. Complete CALIBRATION.md.
- [ ] Confirm encoder pin order, resolution and rollover by hand. Validate direction only after adding supported direction sensing. Compare distances with a measured course after approval.
- [ ] Follow SAFETY.md with power isolated. Test timeout, process death, serial loss, network loss and stuck software. Require independent hardware cutoff and deliberate reset.
- [ ] Future driver only after approval. Validate enable polarity, disable, individual direction, emergency stop and obstacle stopping under reviewed conditions. Never infer safe movement from the mock.
- [ ] At the identified station, verify stillness, conduct an entire stationary cycle with authenticated MQTT, corroborate readings and inspect the saved report. Check restart and recovery, then sign the evidence. Physical mobility and real-data evaluation are separate releases.

## Failure isolation

The HTTP concurrency test uses six clients, reopens the database and checks the interrupted inspection ID without republishing. A separate transaction test uses a controlled clock expiry for abandoned reservations on both engines. The mock serial suite includes synchronization, range timeout, sequence mismatch, malformed CRC, reset, missing channel, reconnect and host error propagation. POSIX pseudo-terminals cover actual pyserial timeouts and unplug errors. These tests contain fixture data only. Service supervision or an ESP32 watchdog cannot be inferred from the pseudo-terminal result.

## H14 delivery checks

Run pytest -q tests/test_delivery.py tests/test_training.py with PM_TEST_PG pointing to a disposable server for both engines. Run bash scripts/acceptance.sh on an isolated checkout. Inspect each report for local_at, broker_code 0, broker_at, received, started and terminal. During broker outage expect disconnected, an expired undelivered stop, then 100 unique readings on a new run. Confirm a duplicate command after gateway restart does not start work. Verify the CI run head matches the PR before review. Physical checks above remain mandatory.

### Follow-up recovery checks

With Docker and a generated local demo environment, run python scripts/check_redelivery.py. It uses a disposable loopback broker on a random port. The storage error and failed PUBACK logs are intentional. Expect two DUP deliveries for one start, one fixture execution and two additional latch rejections. This check also runs in scripts/acceptance.sh. Use pytest -q tests/test_journal.py tests/test_training.py with a disposable PostgreSQL database. Verify a restart never restarts work, mismatched confirmations are refused and the original calibration bytes survive evaluation.

Keep traction disconnected. Separately verify Pi storage during power loss, serial recovery, calibration, hardware cutoff and the actual driver under the bench procedure. Neither broker fixtures nor firmware compilation provide physical evidence.

## Release gates

Follow [the release checklist](../RELEASE_CHECKLIST.md). On a fresh isolated Ubuntu Jazzy runner with dependencies from ROS.md run `bash scripts/ci_ros.sh`. Discard the runner afterwards. Require active map, planner and controller, simulated movement interrupted by the latch, station retry, obstacle blocked with zero readings and 100 windows each for normal and overheating. Check launch output for successful Nav2 actions. Obstacle injection tests refusal, not steering around objects. Unit tests cover stale feedback, timeout, corridor limits and stopped-state gating.

During stop, samples already in flight can arrive after the API has queued cancellation. Expect a TelemetryDuringStop warning and a rejection record for each such sample. They must never extend the inspection. Investigate other rejection reasons separately. Browser acceptance requires the dashboard icon to load and fails on observed HTTP 404 responses.
