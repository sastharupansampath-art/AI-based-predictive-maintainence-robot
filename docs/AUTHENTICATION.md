# Authentication and trust boundaries

The initial repository contained no authentication. The development implementation has two separate credential pairs for people and two for MQTT clients.

## Browser to Flask

1. The HTML shell and static files are public. The first fetch to a protected API returns HTTP 401 and a Basic challenge. The browser prompts for a username and password. Use operator with PM_OPERATOR or viewer with PM_VIEWER.
2. The browser sends a Base64-encoded username and password in Authorization on each authenticated request, including the same-origin event stream. Base64 provides no encryption. Keep HTTP on loopback. Remote use requires HTTPS, a trusted reverse proxy and request rate limits.
3. The before_request hook in [apps/api.py](../apps/api.py) handles every /api/ request. It checks the role name and compares password bytes with hmac.compare_digest. Missing credentials, unsupported schemes and incorrect passwords return 401. The app refuses missing, short or identical role secrets at startup.
4. Both roles may read inspection reports, signals, alerts, health and the SSE stream. Only the operator can POST. The X-PM header with value 1 is required on writes as a browser cross-origin safeguard. Cross-origin access is disabled by default. A failed write permission check returns 403. Simulation permits operator telemetry submission for tests. Hardware accepts measurements through MQTT only.
5. There is no application session cookie, OAuth exchange, JWT, refresh token or token database. Browser Basic credentials may remain cached. Close the private browser session after use. Restart the service and terminate streams when rotating passwords. Access is shared by role, so acknowledgements do not identify an individual.

## MQTT

[Setup](../scripts/setup.py) generates four independent random 32-byte secrets. Keep .env private. Only the API needs PM_OPERATOR, PM_VIEWER and PM_API. Only the device process needs PM_GATEWAY. The [client](../src/pm_robot/adapters/mqtt.py) supplies a username and password in MQTT CONNECT and repeats authentication on reconnect.

The [broker](../config/mqtt/mosquitto.conf) disables anonymous connections. Its password file contains salted Mosquitto-format hashes. The [ACL](../config/mqtt/acl) lets api publish commands and read state, results and telemetry. The gateway has the converse permissions. Neither password is included in telemetry or stored in SQLite. The default listener is mapped to host loopback. Restrict access to the Docker network. For a remote Pi, configure a TLS listener, firewall and trusted CA before connecting. Set PM_CA, PM_HOST and PM_PORT on clients.

For rotation, stop API, gateway and broker, securely back up and move both .env and config/mqtt/users.passwd out of the checkout, rerun setup and restart all processes with the new environment. Never commit these files or include Authorization in logs. Serial CRC detects accidental corruption only. Restrict USB access and isolate ROS discovery on a trusted network.
