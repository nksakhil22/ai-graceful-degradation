#!/usr/bin/env bash
set -euo pipefail

TOPICS=(orders payments)
for t in "${TOPICS[@]}"; do
  echo "Creating topic: $t"
  docker exec kafka rpk topic create "$t" --partitions 3 --replicas 1 || true
done
docker exec kafka rpk topic list
