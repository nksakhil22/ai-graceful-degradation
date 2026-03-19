# api-gateway

Async reverse proxy (FastAPI + httpx). Routes `/<prefix>/...` to the matching backend service. Prefixes: `users`, `products`, `orders`, `payments`.

## Dependencies (must be running first)
- **user-service**, **product-service**, **order-service**, **payment-service**

These in turn depend on Postgres, Redis, and Kafka — so in practice, start the full Compose stack.

## Run with Docker Compose (recommended)
From repo root:
```bash
make up
curl http://localhost:8080/health/ready
curl http://localhost:8080/users/1
curl http://localhost:8080/products/
curl -X POST http://localhost:8080/orders/
curl -X POST http://localhost:8080/payments/
```

## Run this service alone in Docker
Override the upstream URLs so the gateway can reach your backends:
```bash
docker build -t api-gateway:dev services/api-gateway
docker run --rm -p 8080:8080 \
  -e USER_SERVICE_URL=http://host.docker.internal:8001 \
  -e PRODUCT_SERVICE_URL=http://host.docker.internal:8002 \
  -e ORDER_SERVICE_URL=http://host.docker.internal:8003 \
  -e PAYMENT_SERVICE_URL=http://host.docker.internal:8004 \
  api-gateway:dev
```

## Run locally (without Docker)
```bash
cd services/api-gateway
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
USER_SERVICE_URL=http://localhost:8001 \
PRODUCT_SERVICE_URL=http://localhost:8002 \
ORDER_SERVICE_URL=http://localhost:8003 \
PAYMENT_SERVICE_URL=http://localhost:8004 \
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

## Run on Kubernetes
Exposed via NodePort `30080` (mapped to host `:8080` by the Kind config).
```bash
kubectl apply -f infra/k8s/gateway/api-gateway.yaml
curl http://localhost:8080/health/ready
```

An HPA scales this deployment; see `infra/k8s/autoscaling/api-gateway-hpa.yaml`.

## Ports
- Container: `8080`
- Host (Compose): `${API_GATEWAY_PORT:-8080}`
- NodePort (K8s): `30080`
