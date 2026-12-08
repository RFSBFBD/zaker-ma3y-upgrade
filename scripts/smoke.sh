#!/usr/bin/env bash
# Container smoke test: brings the stack up, checks migration, readiness, signup, upload, worker job, then graceful stop.
set -euo pipefail
cd "$(dirname "$0")/.."
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-smoke-test-pw}" WEB_PORT="${WEB_PORT:-18080}"
# production mode (secure cookies) refuses the default tombstone secret, so the smoke test supplies a throwaway one
export MSP_TOMBSTONE_SECRET="${MSP_TOMBSTONE_SECRET:-smoke-test-tombstone-secret-0123456789}"
C="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
$C up -d --build
trap '$C logs --no-color --tail=40; $C down -v' EXIT
for i in $(seq 1 60); do curl -fs "localhost:$WEB_PORT/api/ready" && break; sleep 2; done
curl -fs "localhost:$WEB_PORT/api/ready" | grep -qE '"schema":"[0-9]{4}'
curl -fs "localhost:$WEB_PORT/" | grep -q "<app-root"
# nginx must send the CSP that the app was tested under (inline scripts would break the page, wasm is needed by the 3D viewer)
curl -fsI "localhost:$WEB_PORT/" | grep -i '^content-security-policy:' | grep -q "wasm-unsafe-eval"
curl -fs "localhost:$WEB_PORT/" | grep -q "<script>" && { echo "inline script found: blocked by CSP"; exit 1; } || true
# the identity font ships with the build: an external font host is blocked by the same CSP, so the page would
# silently render in the system font. The pre-paint theme script has to be a file too.
curl -fs "localhost:$WEB_PORT/" | grep -q "fonts.googleapis\|fonts.gstatic" && { echo "external font link found: blocked by CSP"; exit 1; } || true
curl -fsI "localhost:$WEB_PORT/theme-init.js" | head -1 | grep -q "200"
curl -fsI "localhost:$WEB_PORT/fonts/cairo-arabic-400.woff2" | head -1 | grep -q "200"
curl -fsI "localhost:$WEB_PORT/fonts/cairo-latin-700.woff2" | head -1 | grep -q "200"
# new signups wait for the admin by default (phone verification); the smoke test turns that off to exercise the normal student path
$C exec -T db psql -U "${POSTGRES_USER:-msp}" -d "${POSTGRES_DB:-msp}" -c "insert into settings(key,value) values ('require_phone_verification','0') on conflict (key) do update set value='0'"
JAR=$(mktemp)
ME=$(curl -fs -c "$JAR" -H 'content-type: application/json' "localhost:$WEB_PORT/api/auth/signup" -d '{"name":"Smoke","phone":"01011112222","password":"smoke-pass-12345","faculty_id":"pharmacy","level":1,"stage":"basic"}')
# signup answers 202 with no session on purpose (it never hints whether the phone exists), so the session comes from an explicit login
ME=$(curl -fs -b "$JAR" -c "$JAR" -H 'content-type: application/json' "localhost:$WEB_PORT/api/auth/login" -d '{"phone":"01011112222","password":"smoke-pass-12345"}')
CSRF=$(echo "$ME" | python3 -c 'import sys,json;print(json.load(sys.stdin)["csrf"])')
SID=$(curl -fs -b "$JAR" -H "x-csrf-token: $CSRF" -H 'content-type: application/json' "localhost:$WEB_PORT/api/subjects" -d '{"name":"Smoke subject"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
printf 'Smoke lecture text. %.0s' $(seq 1 200) > /tmp/smoke.txt
LID=$(curl -fs -b "$JAR" -H "x-csrf-token: $CSRF" -F subject_id="$SID" -F title=smoke -F file=@/tmp/smoke.txt "localhost:$WEB_PORT/api/lectures" | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
for i in $(seq 1 30); do
  S=$(curl -fs -b "$JAR" "localhost:$WEB_PORT/api/lectures/$LID" | python3 -c 'import sys,json;print(json.load(sys.stdin)["status"])')
  echo "lecture status: $S"; [ "$S" = "needs_ai" ] && break; sleep 2
done
[ "$S" = "needs_ai" ]   # converted by the worker; no AI key, so it honestly waits for AI
curl -fs -b "$JAR" -X DELETE -H "x-csrf-token: $CSRF" "localhost:$WEB_PORT/api/lectures/$LID" -o /dev/null
$C stop worker
$C logs worker | grep -q "worker stopped cleanly"
echo SMOKE-OK
