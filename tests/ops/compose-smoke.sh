#!/usr/bin/env bash
# CI-only disposable project. Never stop or delete a user's historical DB.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ "${GITHUB_ACTIONS:-}" != "true" || ! "${GITHUB_RUN_ID:-}" =~ ^[0-9]+$ || ! "${GITHUB_RUN_ATTEMPT:-}" =~ ^[0-9]+$ ]]; then
  echo "This destructive smoke is restricted to an isolated CI runner." >&2
  exit 2
fi
project="laplytics-ops-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
compose=(docker compose --project-name "$project")
export POSTGRES_PASSWORD="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export ENABLE_LIVE_FIXTURE=false
cleanup() {
  "${compose[@]}" down --volumes --remove-orphans >/dev/null 2>&1 || true
}
trap cleanup EXIT
base=http://127.0.0.1:8000
wait_code() {
  local path="$1" expected="$2" code
  for _ in $(seq 1 45); do
    code="$(curl -sS --max-time 5 -o /dev/null -w '%{http_code}' "$base$path" 2>/dev/null || true)"
    if [[ "$code" == "$expected" ]]; then return 0; fi
    sleep 2
  done
  echo "Expected HTTP $expected at $path, last status $code" >&2
  return 1
}
"${compose[@]}" up --build -d
wait_code /health/ready 200
wait_code /health 200
test "$("${compose[@]}" exec -T backend id -u)" = 10001
"${compose[@]}" exec -T backend python -m scripts.monitor_service --samples 1
test "$(curl -sS --max-time 5 -X POST -o /dev/null -w '%{http_code}' "$base/api/v1/laps")" = 403
wait_code /api/v1/live/health 404
# Exercise production preflight in the image, without connecting to a database.
"${compose[@]}" exec -T -e ENVIRONMENT=production backend python -m scripts.serve_historical --check
if "${compose[@]}" exec -T -e ENVIRONMENT=production -e SECRET_KEY=invalid backend python -m scripts.serve_historical --check >/dev/null 2>&1; then
  echo "Production startup accepted an invalid secret" >&2
  exit 1
fi
# Deliberately interrupt only this disposable CI database. Liveness is separate.
"${compose[@]}" stop postgres
wait_code /health 200
wait_code /health/ready 503
if "${compose[@]}" exec -T backend python -m scripts.monitor_service --samples 1; then
  echo "Monitor accepted database outage" >&2
  exit 1
fi
"${compose[@]}" start postgres
wait_code /health/ready 200
"${compose[@]}" exec -T backend python -m scripts.monitor_service --samples 1
"${compose[@]}" restart backend
wait_code /health/ready 200
echo "Disposable historical Compose startup, read-only policy, database recovery, and restart passed."
