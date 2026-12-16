#!/usr/bin/env bash
# Beacon end-to-end smoke test against the running docker stack.
# Run after `just up`. Needs only bash + curl + python3 (no jq).
set -euo pipefail

BASE="${BEACON_URL:-http://localhost:8000}"
MAIL="${MAILPIT_URL:-http://localhost:8025}"

CH_ID=""; OK_ID=""; BAD_ID=""; PUSH_ID=""

pass() { echo "PASS: $1"; }
fail() { echo "FAIL: $1" >&2; exit 1; }

# python3 JSON field extractor: jget '<expr>' reads JSON on stdin.
jget() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

cleanup() {
  echo "--- cleanup ---"
  for pair in "monitors:${OK_ID}" "monitors:${BAD_ID}" "monitors:${PUSH_ID}"; do
    kind="${pair%%:*}"; id="${pair##*:}"
    [ -n "$id" ] && curl -s -o /dev/null -X DELETE "$BASE/api/$kind/$id" || true
  done
  [ -n "$CH_ID" ] && curl -s -o /dev/null -X DELETE "$BASE/api/channels/$CH_ID" || true
  echo "cleanup done"
}
trap cleanup EXIT

echo "== Beacon e2e (base=$BASE mail=$MAIL) =="

# 1. health + readiness
[ "$(curl -sS "$BASE/api/healthz" | jget "d['status']")" = "ok" ] || fail "healthz not ok"
pass "healthz ok"
[ "$(curl -sS "$BASE/api/readyz" | jget "d['status']")" = "ready" ] || fail "readyz not ready"
pass "readyz ok"

# 2. email channel
CH_ID="$(curl -sS -X POST "$BASE/api/channels" -H 'Content-Type: application/json' \
  -d '{"name":"e2e-email","type":"email","config":{"to":"e2e@example.com"}}' | jget "d['id']")"
[ -n "$CH_ID" ] || fail "channel create returned no id"
pass "channel created id=$CH_ID"

# 3. http monitors
OK_ID="$(curl -sS -X POST "$BASE/api/monitors" -H 'Content-Type: application/json' \
  -d '{"name":"e2e-ok","type":"http","target":"http://api:8000/api/healthz","interval_s":10}' | jget "d['id']")"
BAD_ID="$(curl -sS -X POST "$BASE/api/monitors" -H 'Content-Type: application/json' \
  -d '{"name":"e2e-bad","type":"http","target":"http://api:8000/api/nope","interval_s":10,"config":{"expected_status":[200]}}' | jget "d['id']")"
pass "monitors created ok=$OK_ID bad=$BAD_ID"

# 4. poll until e2e-ok is up and e2e-bad is down (60s)
ok_status=""; bad_status=""
for _ in $(seq 1 30); do
  ok_status="$(curl -sS "$BASE/api/monitors/$OK_ID" | jget "d['status']")"
  bad_status="$(curl -sS "$BASE/api/monitors/$BAD_ID" | jget "d['status']")"
  [ "$ok_status" = "up" ] && [ "$bad_status" = "down" ] && break
  sleep 2
done
[ "$ok_status" = "up" ] || fail "e2e-ok status=$ok_status (want up)"
[ "$bad_status" = "down" ] || fail "e2e-bad status=$bad_status (want down)"
pass "e2e-ok up, e2e-bad down"

# 5. open incident exists for e2e-bad
export E2E_BAD="$BAD_ID"
curl -sS "$BASE/api/incidents?open=true" | python3 -c "
import json,sys,os
rows = json.load(sys.stdin)
assert any(r['monitor_id'] == int(os.environ['E2E_BAD']) for r in rows), 'no open incident for e2e-bad'
" || fail "no open incident for e2e-bad"
pass "open incident for e2e-bad"

# 6. Mailpit got an email about e2e-bad (poll 30s)
found=""
for _ in $(seq 1 10); do
  if curl -sS "$MAIL/api/v1/messages" | python3 -c "
import json,sys
d = json.load(sys.stdin)
msgs = d.get('messages', d if isinstance(d, list) else [])
sys.exit(0 if any('e2e-bad' in (m.get('Subject') or '') for m in msgs) else 1)
"; then found=1; break; fi
  sleep 3
done
[ -n "$found" ] || fail "mailpit has no email with subject containing e2e-bad"
pass "mailpit email for e2e-bad"

# 7. push monitor heartbeat
PUSH_OUT="$(curl -sS -X POST "$BASE/api/monitors" -H 'Content-Type: application/json' \
  -d '{"name":"e2e-push","type":"push","interval_s":10}')"
PUSH_ID="$(echo "$PUSH_OUT" | jget "d['id']")"
TOKEN="$(echo "$PUSH_OUT" | jget "d['config']['token']")"
[ -n "$TOKEN" ] || fail "push monitor has no token"
curl -sS "$BASE/api/push/$TOKEN" | grep -q '"ok":true' || fail "push heartbeat failed"
[ "$(curl -sS "$BASE/api/monitors/$PUSH_ID" | jget "d['status']")" = "up" ] || fail "push monitor not up"
pass "push heartbeat up"

# 8. status page, metrics, badge, config export
curl -sS "$BASE/api/status" | grep -q "e2e-ok" || fail "/api/status missing e2e-ok"
pass "status contains e2e-ok"
curl -sS "$BASE/api/metrics" | grep -q "beacon_monitor_up" || fail "/api/metrics missing beacon_monitor_up"
pass "metrics contain beacon_monitor_up"
CTYPE="$(curl -sS -D - -o /dev/null "$BASE/api/monitors/$OK_ID/status.svg" | grep -i '^content-type:' | tr -d '\r' || true)"
echo "$CTYPE" | grep -qi "image/svg+xml" || fail "badge content-type wrong: $CTYPE"
pass "badge svg ($CTYPE)"
curl -sS "$BASE/api/config/export" | grep -q "e2e-ok" || fail "config export missing e2e-ok"
pass "config export contains e2e-ok"

# 9. delete everything (trap also covers failures)
curl -sS -o /dev/null -w '%{http_code}' -X DELETE "$BASE/api/monitors/$OK_ID" | grep -q 204 || fail "delete e2e-ok"
curl -sS -o /dev/null -w '%{http_code}' -X DELETE "$BASE/api/monitors/$BAD_ID" | grep -q 204 || fail "delete e2e-bad"
curl -sS -o /dev/null -w '%{http_code}' -X DELETE "$BASE/api/monitors/$PUSH_ID" | grep -q 204 || fail "delete e2e-push"
curl -sS -o /dev/null -w '%{http_code}' -X DELETE "$BASE/api/channels/$CH_ID" | grep -q 204 || fail "delete channel"
OK_ID=""; BAD_ID=""; PUSH_ID=""; CH_ID=""
pass "deleted all created resources"

echo "== ALL E2E CHECKS PASSED =="
