#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
K8S="$ROOT/infra/k8s"

kubectl apply -f "$K8S/namespaces/"
kubectl apply -f "$K8S/monitoring/namespace.yaml"

# Apply every manifest under monitoring/ except:
#   - helm-values.yaml: a Helm values file (consumed by install-monitoring-helm.sh),
#     not a kubernetes manifest. kubectl apply rejects it with a validation error.
#   - *.example.yaml: templates for the user to copy + fill in (gitignored real
#     files sit alongside them).
for f in "$K8S/monitoring/"*.yaml; do
  base="$(basename "$f")"
  [[ "$base" == "helm-values.yaml" ]] && continue
  [[ "$base" == *.example.yaml ]] && continue
  kubectl apply -f "$f"
done

kubectl apply -f "$K8S/configmaps/"

# Apply secrets, skipping the .example.yaml templates.
for f in "$K8S/secrets/"*.yaml; do
  [[ "$(basename "$f")" == *.example.yaml ]] && continue
  kubectl apply -f "$f"
done
kubectl apply -f "$K8S/postgres/"
kubectl apply -f "$K8S/redis/"
kubectl apply -f "$K8S/kafka/"
kubectl apply -f "$K8S/services/"
kubectl apply -f "$K8S/gateway/"
kubectl apply -f "$K8S/ai-agent/"
kubectl apply -f "$K8S/rbac/"
kubectl apply -f "$K8S/frontend/"
kubectl apply -f "$K8S/autoscaling/"

echo "Waiting for deployments to become available..."
kubectl -n app wait --for=condition=Available deployment --all --timeout=300s || true
kubectl -n app get pods,svc,hpa
