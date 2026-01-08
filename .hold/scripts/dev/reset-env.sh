#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
docker compose -f infra/compose/docker-compose.yml --env-file .env down -v --remove-orphans
echo "Environment reset."
