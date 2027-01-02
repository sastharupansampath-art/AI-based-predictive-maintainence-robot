# Authentication and trust boundaries

The initial repository contained no authentication. The development implementation has two separate credential pairs for people and two for MQTT clients.

## Browser to Flask

1. The HTML shell and static files are public. The first fetch to a protected API returns HTTP 401 and a Basic challenge. The browser prompts for a username and password. Use operator with PM_OPERATOR or viewer with PM_VIEWER.
2. The browser sends a Base64-encoded username and password in Authorization on each authenticated request, including the same-origin event stream. Base64 provides no encryption. Keep HTTP on loopback. Remote use requires HTTPS, a trusted reverse proxy and request rate limits.
3. The Flask hooks in src/pm_robot/adapters/security.py validate Werkzeug scrypt hashes. Local demo passwords are hashed at startup. For production set PM_SECURE=1 and supply PM_OPERATOR_HASH and PM_VIEWER_HASH using werkzeug.security.generate_password_hash on distinct private passwords. Omit plaintext variables. Use a TLS reverse proxy, block direct backend access and use dedicated MQTT credentials. Never enable debug logging of headers.
4. Basic establishes an HttpOnly SameSite=Strict cookie scoped to /api and Secure in production. Machine clients exchange Basic once at POST /api/v1/session with X-PM set to 1. Send the returned token as Authorization Bearer. No local storage or token logging. Opaque random sessions expire after 1800 seconds, are bounded to 512 per service, and vanish on restart. DELETE the same route with X-PM to revoke. Close private browser windows to clear cached Basic credentials. Revocation does not disable a password.
5. Every protected write requires X-PM set to 1. Only session operations permit viewer writes. Invalid credentials return 401, missing permission 403. PM_LOGIN_LIMIT defaults to ten failed attempts per client address per minute. A proxy shares this limit unless configured for trusted forwarding. Audit records contain role, endpoint, time and status. Shared roles cannot attribute an action to an individual.

## MQTT

[Setup](../scripts/setup.py) generates four independent random 32-byte secrets. Keep .env private. Only the API needs PM_OPERATOR, PM_VIEWER and PM_API. Only the device process needs PM_GATEWAY. The [client](../src/pm_robot/adapters/mqtt.py) supplies a username and password in MQTT CONNECT and repeats authentication on reconnect.

The [broker](../config/mqtt/mosquitto.conf) disables anonymous connections. Its password file contains salted Mosquitto-format hashes. The [ACL](../config/mqtt/acl) lets api publish commands and read state, results and telemetry. The gateway has the converse permissions. Neither password is included in telemetry or stored in SQLite. The default listener is mapped to host loopback. Restrict access to the Docker network. For a remote Pi, configure a TLS listener, firewall and trusted CA before connecting. Set PM_CA, PM_HOST and PM_PORT on clients.

For rotation, stop API, gateway and broker, securely back up and move both .env and config/mqtt/users.passwd out of the checkout, rerun setup and restart all processes with the new environment. Never commit these files or include Authorization in logs. Serial CRC detects accidental corruption only. Restrict USB access and isolate ROS discovery on a trusted network.

## Command boundary

Use a fresh Idempotency-Key per intended inspection and retain it across retries of that same request. It grants no permissions. See [lease recovery](DATABASE.md). The operator role can request a software stop. Clearing the device latch requires separate access to the ROS service or Linux process. Restrict both to trusted operators. Neither route controls an independent emergency disconnect.

## Transport test

Run the [isolated TLS drill](DEPLOYMENT.md#reproducing-release-checks) before provisioning. Verify external HTTP and plaintext MQTT are unreachable from client networks. Keep the backend loopback-only behind nginx, distribute the approved CA and isolate gateway and API broker identities. Test credentials are ephemeral.
