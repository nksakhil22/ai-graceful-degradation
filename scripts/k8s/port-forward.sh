#!/usr/bin/env bash
set -euo pipefail
# Useful when extraPortMappings aren't in use, or for hitting the ai-agent directly.
kubectl -n app port-forward svc/api-gateway 8080:8080 &
kubectl -n app port-forward svc/frontend 3000:3000 &
kubectl -n app port-forward svc/ai-agent 8010:8000 &
wait
