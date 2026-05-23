#!/usr/bin/env bash
# Scenario 2: kill product-service, watch breaker open and fallback engage.
set -euo pipefail
GATEWAY="${GATEWAY:-http://localhost:8080}"
SVC="${SVC:-product-service}"

echo "→ scaling $SVC to 0 replicas"
if command -v kubectl >/dev/null 2>&1; then
  kubectl -n app scale deploy/"$SVC" --replicas=0
else
  docker compose stop "$SVC"
fi

echo "→ driving traffic; expect breaker to trip and fallback to cache"
for i in $(seq 1 30); do
  curl -s "$GATEWAY/products/" > /dev/null || true
  sleep 0.3
done
echo "✓ dashboard should show product-service red, breaker open, level → 1"
