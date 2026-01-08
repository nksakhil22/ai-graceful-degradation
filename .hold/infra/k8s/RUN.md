# infra/k8s — Kubernetes deployment

Kubernetes manifests for the full stack. Designed for a local Kind cluster but the YAML is portable to any cluster (adjust NodePorts / storage as needed).

## Dependencies
- **Docker** — used to build service images
- **kind** — local Kubernetes cluster
- **kubectl** — to apply manifests
- **metrics-server** — required for HPA (installed automatically by `scripts/k8s/create-cluster.sh`)
- All service images must be **built and loaded** into the cluster before applying deployments. Manifests use `imagePullPolicy: Never` with local tags like `user-service:dev`, so a missing image fails loudly as `ErrImageNeverPull` instead of silently using a stale cached image. Run `scripts/k8s/build-and-load-images.sh` first.

## Run (full flow, from repo root)
```bash
./scripts/k8s/create-cluster.sh            # create Kind cluster + metrics-server
./scripts/k8s/build-and-load-images.sh     # build + kind-load every service image
./scripts/k8s/apply-all.sh                 # apply all manifests in dependency order
```

The `apply-all.sh` order is:
1. `namespaces/`
2. `configmaps/`
3. `secrets/`
4. `postgres/` → `redis/` → `kafka/`
5. `services/` (user, product, order, payment)
6. `gateway/`
7. `ai-agent/` + `rbac/`
8. `frontend/`
9. `autoscaling/` (HPA)

## Apply manifests manually (if not using the script)
```bash
kubectl apply -f infra/k8s/namespaces/
kubectl apply -f infra/k8s/configmaps/
kubectl apply -f infra/k8s/secrets/
kubectl apply -f infra/k8s/postgres/
kubectl apply -f infra/k8s/redis/
kubectl apply -f infra/k8s/kafka/
kubectl -n app wait --for=condition=Ready pod -l app=postgres --timeout=120s
kubectl apply -f infra/k8s/services/
kubectl apply -f infra/k8s/gateway/
kubectl apply -f infra/k8s/ai-agent/
kubectl apply -f infra/k8s/rbac/
kubectl apply -f infra/k8s/frontend/
kubectl apply -f infra/k8s/autoscaling/
```

## Initialise the database (first time only)
```bash
kubectl -n app exec deploy/postgres -- \
  psql -U appuser -d appdb -c "
    CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, name TEXT);
    CREATE TABLE IF NOT EXISTS products (id TEXT PRIMARY KEY, name TEXT);
    CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, user_id TEXT, status TEXT);
    CREATE TABLE IF NOT EXISTS payments (id TEXT PRIMARY KEY, order_id TEXT, status TEXT);
  "
```

## Verify
```bash
kubectl -n app get pods,svc,hpa
kubectl -n app logs deploy/ai-agent --tail=50
curl http://localhost:8080/users/1          # via NodePort 30080
open http://localhost:3000                   # via NodePort 30000
```

## Tear down
```bash
./scripts/k8s/delete-cluster.sh
```

## Notes
- The `ai-agent` has no NodePort — use `kubectl -n app port-forward svc/ai-agent 8010:8000` to hit its `/status`.
- `ai-agent` is kept at 1 replica intentionally. HPA targets `api-gateway` instead. See `docs/architecture/overview.md`.
- RBAC for the agent is namespace-scoped (`Role`, not `ClusterRole`) and grants only the verbs needed by the scaler.
