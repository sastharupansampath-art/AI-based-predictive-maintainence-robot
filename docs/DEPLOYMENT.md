# Deployment runbook

The checkout uses editable Python installation because config and assets are outside src. Keep the checkout available. Python 3.12 and the tested direct dependencies are listed in pyproject.toml and deploy/constraints.txt. Use a dedicated machine or isolated network. Budget disk space for telemetry and SQLite backups. The demo exposes the broker and HTTP listener to loopback only.

## Local installation

- Linux with python3.12-venv, Git and Docker Compose v2. Run ./deploy/install.sh then .venv/bin/python scripts/demo.py from the checkout. The script creates credentials only if .env is absent. Do not copy the comments-only environment example over generated credentials.
- Windows 11 with Git, Python launcher 3.12 and Docker Desktop Linux containers. Run .\deploy\install.ps1 in PowerShell then .\.venv\Scripts\python.exe scripts\demo.py. Protect .env with local account ACLs.
- Stop using Ctrl+C and docker compose down. Check /api/v1/ready using operator or viewer access. If a job remains active after a crash, restart one API and let recovery mark it interrupted.
- Ubuntu 24.04 with Jazzy and Harmonic uses [the ROS procedure](ROS.md) instead of the functional simulator.

## Container lab

Run python scripts/setup.py once if credentials do not exist. From the checkout run these commands.

~~~bash
docker build -t pm-robot:local .
docker compose -p pmstack -f compose.backend.yaml up -d --no-build
docker compose -p pmstack -f compose.backend.yaml ps
docker compose -p pmstack -f compose.backend.yaml down
~~~

Set PM_HTTP_PORT in the shell before starting to change the loopback port. Use a separate project name from the native demo. The broker has no host port. SQLite lives in the records volume. Do not use down -v unless intentionally discarding it. The container runs as UID 10001. If the build must trust an organizational CA, pass --secret id=ca,src=/path/to/trusted-bundle.pem to docker build. The build mount is temporary. Do not disable TLS verification.

## Remote deployment

Install and run the API separately under a dedicated unprivileged account with PM_BIND=127.0.0.1. Supply the hashed credentials described in [Authentication](AUTHENTICATION.md), PM_SECURE=1, PM_API and PM_DB from protected service settings. The local demo supervisor discards overrides and must not be used for remote hosting. Adapt deploy/nginx.conf for a trusted hostname and certificate. Test nginx -t and verify HTTPS before exposing it. Forward only the authenticated HTTP service over TLS. For Pi or other remote MQTT clients install deploy/mosquitto-tls.conf, the ACL and generated password file with broker-readable permissions. Provision separate certificates and private keys with a matching broker hostname. Restrict port 8883 and close port 1883. Use PM_HOST, PM_PORT=8883 and PM_CA pointing to the issuing CA on every client. Verify that untrusted certificates and wrong roles are rejected. These remote configurations require site testing.

See [Database](DATABASE.md) for schema and PostgreSQL. For SQLite use python scripts/backup.py robot.db snapshot.db and verify recovery using python scripts/backup.py snapshot.db restored.db. Both commands refuse to overwrite existing targets. Restart with PM_DB set to the restored path. Keep credentials and data outside source control.

## Raspberry Pi and ESP32 · NOT VERIFIED

1. Identify the Pi, USB power limits and OS architecture. Use supported 64-bit Linux with Python 3.12. Keep the API and model on the workstation if resources or wheels are limited.
2. Copy the same reviewed revision to the Pi. Create a venv, install paho-mqtt>=2, numpy, PyYAML, jsonschema and pyserial. Export PYTHONPATH="$PWD/src". Give the non-root account access to the verified /dev/serial/by-id device. Check ownership and dialout membership.
3. With traction power disconnected, verify the board against firmware/esp32/platformio.ini. On the development host install PlatformIO in a venv, run pio device list, then pio run -d firmware/esp32. After hardware review only, flash with pio run -d firmware/esp32 -t upload --upload-port DEVICE where DEVICE is the verified port. Confirm reset, motor-disable and sensor behavior per HARDWARE.md.
4. Set PM_MODE=hardware on both sides. Supply PM_SERIAL, PM_GATEWAY and broker TLS settings on the Pi. On the workstation use a separate PM_DB and API credentials. Run python apps/api.py and python apps/hardware.py on the respective hosts. Stop other gateways. Follow [Pi setup](PI.md). Verify asset identity, clearance and traction isolation, then follow the deliberate reset in [Safety](SAFETY.md) before a stationary inspection. Stop the inspection, confirm zero outputs, stop gateway then API and finally the broker. Disconnect power before wiring changes.

## Troubleshooting

|Symptom|Check|
|---|---|
|401 or 429|Use a private session. Wait a minute after rate limiting. Confirm role and password.|
|Offline|Check broker logs, heartbeat age, profile, TLS clock, ACL and PM_HOST.|
|UNKNOWN|Review signal quality, calibration and model version.|
|Missing readings|Inspect rejected metadata, clock synchronization and database space.|
|Serial timeout|Isolate traction. Check USB permissions, restart the gateway and begin a new inspection.|
|Gazebo no motion|Check /clock, /scan, /drive/odom and controllers. Remove the hazard before resetting the latch.|

## Reproducing release checks

On Linux install Python 3.12 with venv, Docker Compose, nginx and OpenSSL. Run `sh deploy/install.sh` then `.venv/bin/python scripts/tls_check.py` as a regular Docker user with nginx on PATH. The test generates isolated credentials, a temporary trust root and loopback listeners. It checks nginx syntax, trusted and rejected connections, bad login, ACL denial, credential leakage in captured logs, plaintext rejection on the TLS port and restart recovery. Independently check site DNS, firewall exposure, renewal and external trust before deployment.

PowerShell installation requires an account permitted to run local scripts on NTFS. Use a fresh checkout without inherited PM_* overrides. The installer restricts .env to the current identity. Keep both credential files private and regenerate together offline if incomplete. Windows CI uses native Mosquitto extracted from a checksum-checked installer, a local test server and two startup cycles. Docker Desktop, Windows services, interactive Windows 11 and USB drivers need separate checks. Use `.venv\Scripts\python.exe -m serial.tools.list_ports -v` for discovery only. Use Ubuntu for Gazebo, nginx and the disposable database drill.

Refresh the Python base with `docker buildx imagetools inspect python:3.12-slim`. Review the manifest digest and supported platforms, update FROM, rebuild with --pull and repeat the UID, dependency and smoke checks. Review constrained versions in deploy/constraints.txt on Linux and Windows together. Broker tags, hosted images, apt and build tools can still change. Run `python scripts/check_tracking.py` after staging. This path check cannot detect arbitrary secrets. Review diffs and keep site data outside the checkout.
