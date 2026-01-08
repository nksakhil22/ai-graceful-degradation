#!/usr/bin/env bash
# Drive a sustained order flood for $DURATION seconds and print Kafka
# consumer-lag stats every $SAMPLE_INTERVAL seconds. The payment-service
# consumer has a 0.5s per-record slowdown (PAYMENT_CONSUMER_SLOWDOWN_SECONDS),
# so producing faster than that creates visible lag.
#
# Usage:
#   scripts/dev/demo-consumer-lag.sh              # 60s flood, 5s samples
#   DURATION=90 RATE=15 scripts/dev/demo-consumer-lag.sh
#   GATEWAY=http://1.2.3.4:8080 scripts/dev/demo-consumer-lag.sh
set -euo pipefail

GATEWAY="${GATEWAY:-http://localhost:8080}"
DURATION="${DURATION:-60}"          # total flood seconds
RATE="${RATE:-10}"                  # POSTs per second
SAMPLE_INTERVAL="${SAMPLE_INTERVAL:-5}"
GROUP="${GROUP:-payment-service}"
TOPIC="${TOPIC:-orders}"
NS="${NS:-app}"

# pretty colors only if stdout is a tty
if [ -t 1 ]; then
  BOLD=$'\033[1m'; DIM=$'\033[2m'; RESET=$'\033[0m'; GREEN=$'\033[32m'; AMBER=$'\033[33m'; RED=$'\033[31m'
else
  BOLD=''; DIM=''; RESET=''; GREEN=''; AMBER=''; RED=''
fi

require() {
  command -v "$1" >/dev/null 2>&1 || { echo "ERROR: missing $1" >&2; exit 1; }
}
require curl
require kubectl

readlag() {
  # Returns one integer: total lag across all partitions for $GROUP/$TOPIC.
  # rpk's columns: TOPIC PARTITION CURRENT-OFFSET LOG-START-OFFSET LOG-END-OFFSET LAG MEMBER-ID CLIENT-ID HOST
  # LAG is column 6; treat non-numeric entries (e.g. "-") as 0.
  kubectl -n "$NS" exec deploy/kafka -- rpk group describe "$GROUP" 2>/dev/null \
    | awk -v t="$TOPIC" '
        $1==t {
          v=$6
          if (v ~ /^[0-9]+$/) sum += v
        }
        END { print (sum=="" ? 0 : sum) }
      '
}

readhwm() {
  # Topic high-watermark across all partitions. rpk -p columns:
  #   PARTITION LEADER EPOCH REPLICAS LOG-START-OFFSET HIGH-WATERMARK
  # HIGH-WATERMARK is the last column; skip header; ignore non-numeric.
  kubectl -n "$NS" exec deploy/kafka -- rpk topic describe "$TOPIC" -p 2>/dev/null \
    | awk 'NR>1 {
        v=$NF
        if (v ~ /^[0-9]+$/) sum += v
      }
      END { print (sum=="" ? 0 : sum) }'
}

readoutbox() {
  kubectl -n "$NS" exec deploy/redis -- redis-cli LLEN orders:outbox 2>/dev/null || echo 0
}

print_row() {
  local elapsed="$1" hwm="$2" lag="$3" outbox="$4"
  local color="$GREEN"
  if   [ "$lag" -gt 100 ]; then color="$RED"
  elif [ "$lag" -gt 20  ]; then color="$AMBER"
  fi
  printf "  ${DIM}t=%3ss${RESET}  HWM=%-6s  ${BOLD}${color}LAG=%-6s${RESET}  outbox=%s\n" \
    "$elapsed" "$hwm" "$lag" "$outbox"
}

# ---------------------------------------------------------------- preflight
echo "${BOLD}== preflight ==${RESET}"
echo "  gateway:     $GATEWAY"
echo "  duration:    ${DURATION}s @ ${RATE} rps  → ~$((DURATION * RATE)) orders"
echo "  consumer:    group=$GROUP topic=$TOPIC"
echo

curl -fsS "$GATEWAY/status" >/dev/null || { echo "ERROR: gateway $GATEWAY/status not reachable" >&2; exit 1; }
kubectl -n "$NS" get deploy kafka payment-service order-service redis >/dev/null

echo "${BOLD}== baseline ==${RESET}"
print_row 0 "$(readhwm)" "$(readlag)" "$(readoutbox)"
echo

# ---------------------------------------------------------------- flood
echo "${BOLD}== flooding ==${RESET}"
START=$(date +%s)
DEADLINE=$(( START + DURATION ))
PERIOD_MS=$(( 1000 / RATE ))

# Background flood — fire one POST every PERIOD_MS, fire-and-forget.
(
  body='{"user_id":"1","items":[{"product_id":"p-1","qty":1}]}'
  while [ "$(date +%s)" -lt "$DEADLINE" ]; do
    curl -sL -o /dev/null \
      -X POST "$GATEWAY/orders/" \
      -H "Content-Type: application/json" \
      -d "$body" &
    # sub-second sleep
    python3 -c "import time; time.sleep($PERIOD_MS / 1000.0)" 2>/dev/null \
      || sleep 0.1
  done
  wait
) &
FLOOD_PID=$!

# ---------------------------------------------------------------- sample loop
NEXT=$(( START + SAMPLE_INTERVAL ))
while [ "$(date +%s)" -lt "$DEADLINE" ]; do
  sleep 1
  if [ "$(date +%s)" -ge "$NEXT" ]; then
    NOW=$(date +%s)
    print_row "$((NOW - START))" "$(readhwm)" "$(readlag)" "$(readoutbox)"
    NEXT=$(( NEXT + SAMPLE_INTERVAL ))
  fi
done

wait "$FLOOD_PID" 2>/dev/null || true
echo

# ---------------------------------------------------------------- drain
echo "${BOLD}== flood ended; watching drain (up to 60s) ==${RESET}"
DRAIN_DEADLINE=$(( $(date +%s) + 60 ))
LAST_LAG=$(readlag)
while [ "$(date +%s)" -lt "$DRAIN_DEADLINE" ]; do
  sleep "$SAMPLE_INTERVAL"
  LAG=$(readlag)
  NOW=$(date +%s)
  print_row "$((NOW - START))" "$(readhwm)" "$LAG" "$(readoutbox)"
  if [ "$LAG" -eq 0 ]; then
    echo "${GREEN}  → consumer caught up.${RESET}"
    break
  fi
  LAST_LAG=$LAG
done

echo
echo "${BOLD}== done ==${RESET}"
echo "Watch the dashboard's 'kafka:lag · orders' bar during the flood for the visual."