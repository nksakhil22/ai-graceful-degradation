# user-service

FastAPI service for users. Exposes `/health/live`, `/health/ready`, `GET /users/{id}`.

## Dependencies (must be running first)
- **Postgres** — on `$POSTGRES_HOST:$POSTGRES_PORT`, DB `$POSTGRES_DB`, user `$POSTGRES_USER`
- **Redis** — on `$REDIS_HOST:$REDIS_PORT`

The full Compose stack (`make up` from repo root) starts these automatically.

## Run with Docker Compose (recommended)
From repo root:
```bash
make up                       # starts postgres, redis, and this service
curl http://localhost:8001/health/ready
curl http://localhost:8001/users/1
```

## Run this service alone in Docker
Assumes Postgres and Redis are reachable on the host:
```bash
docker build -t user-service:dev services/user-service
docker run --rm -p 8001:8000 \
  -e POSTGRES_HOST=host.docker.internal -e POSTGRES_PORT=5432 \
  -e POSTGRES_DB=appdb -e POSTGRES_USER=appuser -e POSTGRES_PASSWORD=apppass \
  -e REDIS_HOST=host.docker.internal -e REDIS_PORT=6379 \
  user-service:dev
```

## Run locally (without Docker)
```bash
cd services/user-service
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Run on Kubernetes
Applied as part of `./scripts/k8s/apply-all.sh`. Depends on the `postgres` and `redis` Deployments in the `app` namespace and on `app-config` / `app-secrets`.
```bash
kubectl apply -f infra/k8s/services/user-service.yaml
kubectl -n app port-forward svc/user-service 8001:8000
```

## Ports
- Container: `8000`
- Host (Compose): `${USER_SERVICE_PORT:-8001}`
