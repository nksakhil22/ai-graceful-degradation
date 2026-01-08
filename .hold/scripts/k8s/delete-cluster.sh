#!/usr/bin/env bash
set -euo pipefail
CLUSTER=${CLUSTER:-agd}
kind delete cluster --name "$CLUSTER"
