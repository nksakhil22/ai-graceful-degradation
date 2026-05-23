#!/usr/bin/env bash
# Scenario 1: baseline — show a healthy system, no failures.
set -euo pipefail
GATEWAY="${GATEWAY:-http://localhost:8080}"

echo "→ baseline traffic against $GATEWAY"
for i in $(seq 1 20); do
  curl -s "$GATEWAY/users/1" > /dev/null
  curl -s "$GATEWAY/products/" > /dev/null
  sleep 0.25
done
echo "✓ system should read level 0, all breakers closed"
