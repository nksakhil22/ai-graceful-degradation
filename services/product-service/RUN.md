# product-service

FastAPI service for products. Exposes `/health/live`, `/health/ready`, `GET /products`.

## Dependencies (must be running first)
- **Postgres** — on `$POSTGRES_HOST:$POSTGRES_PORT`
- **Redis** — on `$REDIS_HOST:$REDIS_PORT`

The full Compose stack starts these automatically.

## Run with Docker Compose (recommended)
From repo root:
```bash
make up
curl http://localhost:8002/health/ready
curl http://localhost:8002/products
```

## Run this service alone in Docker
```bash
docker build -t product-service:dev services/product-service
docker run --rm -p 8002:8000 \
  -e POSTGRES_HOST=host.docker.internal -e POSTGRES_PORT=5432 \
  -e POSTGRES_DB=appdb -e POSTGRES_USER=appuser -e POSTGRES_PASSWORD=apppass \
  -e REDIS_HOST=host.docker.internal -e REDIS_PORT=6379 \
  product-service:dev
```

## Run locally (without Docker)
```bash
cd services/product-service
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Run on Kubernetes
```bash
kubectl apply -f infra/k8s/services/product-service.yaml
kubectl -n app port-forward svc/product-service 8002:8000
```

## Ports
- Container: `8000`
- Host (Compose): `${PRODUCT_SERVICE_PORT:-8002}`
