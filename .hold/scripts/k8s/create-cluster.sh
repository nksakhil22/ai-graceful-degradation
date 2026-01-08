#!/usr/bin/env bash
set -euo pipefail
CLUSTER=${CLUSTER:-agd}
HERE="$(cd "$(dirname "$0")" && pwd)"

if ! command -v kind >/dev/null; then
  echo "kind is required: https://kind.sigs.k8s.io/" >&2
  exit 1
fi

if kind get clusters | grep -q "^${CLUSTER}$"; then
  echo "Cluster '${CLUSTER}' already exists."
else
  kind create cluster --name "$CLUSTER" --config "$HERE/kind-config.yaml"
fi

echo "Installing metrics-server (required for HPA)..."
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
# Kind's self-signed kubelet certs require --kubelet-insecure-tls on metrics-server.
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]' || true

kubectl -n kube-system rollout status deployment/metrics-server --timeout=180s || true
echo "Cluster '${CLUSTER}' ready."
