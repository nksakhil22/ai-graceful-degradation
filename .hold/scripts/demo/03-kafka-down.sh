#!/usr/bin/env bash
# Scenario 3: drop kafka, orders must spill into the Redis outbox.
set -euo pipefail
GATEWAY="${GATEWAY:-http://localhost:8080}"

echo "→ stopping kafka"
if command -v kubectl >/dev/null 2>&1; then
  kubectl -n app scale deploy/kafka --replicas=0 || true
else
  docker compose stop kafka
fi

echo "→ posting orders; outbox should grow"
for i in $(seq 1 15); do
  curl -sL -X POST "$GATEWAY/orders/" \
    -H "Content-Type: application/json" \
    -d '{"user_id":"1","items":[{"product_id":"p-1","qty":1}]}' \
    > /dev/null || true
  sleep 0.4
done
echo "✓ check the outbox:"
echo "    kubectl -n app exec deploy/redis -- redis-cli LLEN orders:outbox"
