#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="${NAMESPACE:-monitoring}"
RELEASE="${RELEASE:-kube-prometheus-stack}"
VALUES_FILE="${VALUES_FILE:-infra/k8s/monitoring/helm-values.yaml}"

if ! command -v helm >/dev/null; then
  echo "helm is required: https://helm.sh/docs/intro/install/" >&2
  exit 1
fi

if ! command -v kubectl >/dev/null; then
  echo "kubectl is required: https://kubernetes.io/docs/tasks/tools/" >&2
  exit 1
fi

echo "Ensuring namespace '${NAMESPACE}' exists..."
kubectl get namespace "${NAMESPACE}" >/dev/null 2>&1 || kubectl create namespace "${NAMESPACE}"

echo "Adding/updating Helm repo..."
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update

echo "Installing/upgrading '${RELEASE}' in namespace '${NAMESPACE}'..."
helm upgrade --install "${RELEASE}" prometheus-community/kube-prometheus-stack \
  --namespace "${NAMESPACE}" \
  --values "${VALUES_FILE}" \
  --wait \
  --timeout 10m

echo "Done. Useful checks:"
echo "  kubectl -n ${NAMESPACE} get pods"
echo "  kubectl -n ${NAMESPACE} get svc"
echo "  kubectl -n ${NAMESPACE} port-forward svc/${RELEASE}-prometheus 9090:9090"
echo "  open http://localhost:9090/targets"
echo "  open http://localhost:30300"
