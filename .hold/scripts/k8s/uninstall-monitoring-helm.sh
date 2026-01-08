#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="${NAMESPACE:-monitoring}"
RELEASE="${RELEASE:-kube-prometheus-stack}"

if ! command -v helm >/dev/null; then
  echo "helm is required: https://helm.sh/docs/intro/install/" >&2
  exit 1
fi

echo "Uninstalling '${RELEASE}' from namespace '${NAMESPACE}'..."
helm uninstall "${RELEASE}" --namespace "${NAMESPACE}" || true

echo "Done."
