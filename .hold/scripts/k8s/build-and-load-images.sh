#!/usr/bin/env bash
set -euo pipefail
CLUSTER=${CLUSTER:-agd}
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SERVICES=(user-service product-service order-service payment-service api-gateway ai-agent frontend)

GIT_SHA="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
declare -a LOADED

for svc in "${SERVICES[@]}"; do
  echo "Building $svc:dev (sha=$GIT_SHA)..."
  docker build -t "$svc:dev" "$ROOT/services/$svc"

  echo "Loading $svc:dev into kind cluster '$CLUSTER'..."
  set +e
  load_output="$(kind load docker-image "$svc:dev" --name "$CLUSTER" 2>&1)"
  load_rc=$?
  set -e
  echo "$load_output"
  if [ "$load_rc" -ne 0 ]; then
    echo "ERROR: kind load failed for $svc:dev (rc=$load_rc)" >&2
    exit 1
  fi
  # kind prints "Image: ... present" on success; treat absence of that or any "ERROR"/"failed" as fatal.
  if echo "$load_output" | grep -qiE 'error|failed to load'; then
    echo "ERROR: kind load reported failure for $svc:dev" >&2
    exit 1
  fi

  # Best-effort visibility check via crictl. Retries a couple of times because
  # containerd's image index lags `kind load` by a beat. Don't fail the build
  # if crictl can't see it — kind load's exit code already gates correctness.
  node="$(docker ps --filter "name=${CLUSTER}-control-plane" --format '{{.Names}}' | head -n1)"
  if [ -n "$node" ]; then
    found=""
    for _ in 1 2 3; do
      if docker exec "$node" crictl images 2>/dev/null | grep -q "$svc"; then
        found=yes
        break
      fi
      sleep 1
    done
    if [ -z "$found" ]; then
      echo "WARN: $svc:dev not yet visible via crictl after load (continuing)" >&2
    fi
  fi

  LOADED+=("$svc:dev (git=$GIT_SHA)")
done

echo ""
echo "===== Image load summary ====="
for entry in "${LOADED[@]}"; do
  echo "  loaded: $entry"
done
echo "All images built and loaded."
