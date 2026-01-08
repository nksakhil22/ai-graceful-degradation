#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
COMPOSE="docker compose -f infra/compose/docker-compose.yml --env-file .env"

echo "Waiting for postgres, redis, kafka healthy..."
for _ in $(seq 1 60); do
  ready=true
  for svc in postgres redis kafka; do
    state=$($COMPOSE ps --format '{{.Name}} {{.Health}}' | awk -v s="$svc" '$1==s {print $2}')
    [[ "$state" == "healthy" ]] || ready=false
  done
  $ready && { echo "All infra healthy."; exit 0; }
  sleep 2
done
echo "Timed out waiting for deps" >&2
exit 1
