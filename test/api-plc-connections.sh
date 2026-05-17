#!/usr/bin/env bash
# Manual integration checks for /api/v1/plc-connections and device linkage.
# Prereqs: docker compose up (nginx on :80), migration 004 applied, api image rebuilt.
set -euo pipefail

BASE="${API_BASE:-http://localhost/api/v1}"
SITE_ID="${SITE_ID:-$(docker exec pm_postgres psql -U pm_user -d predictive_maintenance -t -A -c "SELECT id FROM sites LIMIT 1;")}"
DEVICE_TYPE="${DEVICE_TYPE:-11111111-0000-0000-0000-000000000001}"

pass=0
fail=0
assert_status() {
  local name="$1" expect="$2" actual="$3"
  if [[ "$actual" == "$expect" ]]; then
    echo "PASS  $name ($actual)"
    pass=$((pass + 1))
  else
    echo "FAIL  $name (expected $expect, got $actual)"
    fail=$((fail + 1))
  fi
}

echo "API_BASE=$BASE  SITE_ID=$SITE_ID"

code=$(curl -sS -o /dev/null -w "%{http_code}" "$BASE/health")
assert_status "health" "200" "$code"

code=$(curl -sS -o /dev/null -w "%{http_code}" "$BASE/plc-connections?site_id=$SITE_ID")
assert_status "list plc-connections" "200" "$code"

body=$(curl -sS -w "\n%{http_code}" -X POST "$BASE/plc-connections" -H "Content-Type: application/json" \
  -d "{\"site_id\":\"$SITE_ID\",\"name\":\"Test PLC\",\"protocol\":\"modbus_tcp\",\"host\":\"192.168.1.99\",\"port\":502}")
code=$(echo "$body" | tail -1)
json=$(echo "$body" | sed '$d')
assert_status "create plc-connections" "201" "$code"
CONN_ID=$(echo "$json" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

code=$(curl -sS -o /dev/null -w "%{http_code}" -X POST "$BASE/plc-connections" -H "Content-Type: application/json" \
  -d "{\"site_id\":\"$SITE_ID\",\"name\":\"Bad\",\"protocol\":\"not_a_protocol\",\"host\":\"10.0.0.1\"}")
assert_status "invalid protocol" "422" "$code"

code=$(curl -sS -o /dev/null -w "%{http_code}" -X DELETE "$BASE/plc-connections/$CONN_ID?force=true")
assert_status "delete plc-connections" "204" "$code"

echo "---"
echo "Result: $pass passed, $fail failed"
[[ "$fail" -eq 0 ]]
