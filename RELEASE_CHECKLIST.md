# Software release gate

Use a clean checkout of the PR head. Record git rev-parse HEAD and compare it with the run head SHA and checkout summaries. Repeat after every push.

- [ ] Review staged paths, calibration template, Docker context and dependency updates. Run python scripts/check_tracking.py and inspect the diff for secrets.
- [ ] Run the platform installer from README. Check Ruff, formatting, pip check and pytest. Require the native Windows startup, shutdown and SQLite restart test.
- [ ] Run bash scripts/acceptance.sh on isolated Linux with Playwright and Chromium. Require broker redelivery, ACL rejection, all scenarios, dashboard and recovery.
- [ ] Run the [TLS rehearsal](docs/DEPLOYMENT.md) and [PostgreSQL restore](docs/DATABASE.md). Retain the recovery artifact. Test offline archival on a disposable copy.
- [ ] Verify Docker build, UID and Compose smoke. Compile ESP32 only. Run [Gazebo acceptance](docs/ACCEPTANCE.md).
- [ ] Require six passing GitHub jobs on the same SHA. Resolve review findings before a human merge to main. Then open a separate main to development PR and check ancestry.
- [ ] Before site use verify certificate renewal, firewall, disk alerts, off-host backups and service supervision. Retain physical lockout pending independent hardware validation.
