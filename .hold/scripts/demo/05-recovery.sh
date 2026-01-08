#!/usr/bin/env bash
# Scenario 5: restore everything, watch breakers close and degradation drop.
set -euo pipefail
GATEWAY="${GATEWAY:-http://localhost:8080}"

echo "→ restoring all services"
if command -v kubectl >/dev/null 2>&1; then
  for d in product-service order-service payment-service user-service kafka; do
    kubectl -n app scale deploy/"$d" --replicas=1 2>/dev/null || true
  done
else
  docker compose start product-service order-service payment-service user-service kafka
fi

echo "→ probing for recovery"
for i in $(seq 1 30); do
  curl -s "$GATEWAY/status" > /dev/null || true
  sleep 1
done
echo "✓ dashboard should drift back to level 0 with sparkline trail"
