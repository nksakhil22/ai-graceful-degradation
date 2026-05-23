# payment-service

FastAPI service for payments. Exposes `/health/live`, `/health/ready`, `POST /payments`.

## Dependencies (must be running first)
- **Postgres** — on `$POSTGRES_HOST:$POSTGRES_PORT`
- **Redis** — on `$REDIS_HOST:$REDIS_PORT`
- **Kafka (Redpanda)** — on `$KAFKA_BOOTSTRAP_SERVERS`; topic `payments` should exist
  - Create topics: `./scripts/dev/init-topics.sh`

## Run with Docker Compose (recommended)
From repo root:
```bash
make up
./scripts/dev/init-topics.sh
curl http://localhost:8004/health/ready
curl -X POST http://localhost:8004/payments
```

## Run this service alone in Docker
```bash
docker build -t payment-service:dev services/payment-service
docker run --rm -p 8004:8000 \
  -e POSTGRES_HOST=host.docker.internal -e POSTGRES_PORT=5432 \
  -e POSTGRES_DB=appdb -e POSTGRES_USER=appuser -e POSTGRES_PASSWORD=apppass \
  -e REDIS_HOST=host.docker.internal -e REDIS_PORT=6379 \
  -e KAFKA_BOOTSTRAP_SERVERS=host.docker.internal:9092 \
  payment-service:dev
```

## Run locally (without Docker)
```bash
cd services/payment-service
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Run on Kubernetes
```bash
kubectl apply -f infra/k8s/services/payment-service.yaml
kubectl -n app port-forward svc/payment-service 8004:8000
```

## Ports
- Container: `8000`
- Host (Compose): `${PAYMENT_SERVICE_PORT:-8004}`
