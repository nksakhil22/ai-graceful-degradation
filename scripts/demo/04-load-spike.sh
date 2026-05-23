#!/usr/bin/env bash
# Scenario 4: load spike — fire k6 (or a curl flood) and watch HPA + AI agent react.
set -euo pipefail
GATEWAY="${GATEWAY:-http://localhost:8080}"

if command -v k6 >/dev/null 2>&1 && [ -f scripts/loadtest/spike.js ]; then
  echo "→ running k6 spike test"
  k6 run scripts/loadtest/spike.js
else
  echo "→ k6 missing; falling back to curl flood (60s)"
  end=$(( $(date +%s) + 60 ))
  while [ "$(date +%s)" -lt "$end" ]; do
    for _ in 1 2 3 4 5 6 7 8; do
      curl -s "$GATEWAY/products/" > /dev/null &
    done
    wait
  done
fi
echo "✓ HPA should scale gateway; AI agent should propose backend scaling"
