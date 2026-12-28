#!/bin/bash
# Use a dedicated checkout with no other client, broker, or gateway running.
set -eo pipefail
if [ ! -f .env ]; then python scripts/setup.py; fi
python scripts/check_redelivery.py
python scripts/demo.py &
demo=$!
trap 'kill -TERM "$demo" 2>/dev/null || true; wait "$demo" || true; docker compose down' EXIT
set -a
source .env
set +a
for i in {1..60}; do
 if curl -fsS -u "operator:$PM_OPERATOR" http://127.0.0.1:8080/api/v1/ready; then break; fi
 sleep 1
done
python scripts/check_acl.py
python scripts/e2e.py
python scripts/browser.py
python scripts/recovery.py
