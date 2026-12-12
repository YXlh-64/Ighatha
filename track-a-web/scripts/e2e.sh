#!/usr/bin/env sh
# Browser test against a disposable stack (project relief-e2e, port 8001, provider disconnected).
# Usage: sh scripts/e2e.sh            (from track-a-web/; needs Docker and Node)
set -e
cd "$(dirname "$0")/.."
export BROWSER_TEST_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
export APP_PORT=${APP_PORT:-8001}
DC="docker compose -p relief-e2e -f docker-compose.yml -f docker-compose.e2e.yml"
$DC down -v >/dev/null 2>&1 || true   # always start from an empty database
$DC up -d --build --wait
# Gateway fixture: the same verified event through two gateways (school waited 20 minutes).
$DC exec -T app python -m app.cli mesh-fixture --gateway gw-A --age-minutes 20 >/dev/null
$DC exec -T app python -m app.cli mesh-fixture --gateway gw-B --age-minutes 20 >/dev/null
status=0
(cd web && BASE_URL="http://localhost:${APP_PORT}" npx playwright test "$@") || status=$?
[ "${KEEP_E2E_STACK:-0}" = "1" ] || $DC down -v >/dev/null 2>&1 || true
exit $status
