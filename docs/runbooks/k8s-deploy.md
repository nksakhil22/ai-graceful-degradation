# Kubernetes deployment (Kind)

## Prerequisites
- Docker
- `kind`, `kubectl`

## Bring up full stack
```bash
./scripts/k8s/create-cluster.sh            # creates kind cluster + metrics-server
./scripts/k8s/build-and-load-images.sh     # builds and loads all service images
./scripts/k8s/apply-all.sh                 # applies every manifest in order
```

The Kind config maps host ports so you can reach services directly:
- Frontend: http://localhost:3000
- API Gateway: http://localhost:8080

For `ai-agent` (no NodePort) use port-forward:
```bash
kubectl -n app port-forward svc/ai-agent 8010:8000
```

## Verify
```bash
kubectl -n app get pods,svc,hpa
kubectl -n app logs deploy/ai-agent --tail=50
kubectl -n app top pods      # needs metrics-server
```

## Apply order (for reference)
1. namespace
2. configmaps, secrets
3. postgres, redis, kafka
4. backend services
5. api-gateway
6. ai-agent + ServiceAccount + RBAC
7. frontend
8. autoscaling (HPA)

## Tear down
```bash
./scripts/k8s/delete-cluster.sh
```
