# frontend

Static HTML served by nginx. Exposes `/health/live`, `/health/ready`, and a page with buttons that call the API gateway.

## Dependencies (must be running first)
- **api-gateway** — the frontend makes cross-origin requests to it
  - Locally: expected at `http://localhost:8080`
  - The page reads the gateway host from the browser's location (same hostname, port 8080)

## Run with Docker Compose (recommended)
From repo root:
```bash
make up
open http://localhost:3000
```

## Run this service alone in Docker
```bash
docker build -t frontend:dev services/frontend
docker run --rm -p 3000:3000 frontend:dev
# The page will try http://<host>:8080 for the gateway — make sure it's up.
```

## Run locally (without Docker)
Any static file server works:
```bash
cd services/frontend/public
python -m http.server 3000
```

## Run on Kubernetes
Exposed via NodePort `30000` (mapped to host `:3000` by the Kind config).
```bash
kubectl apply -f infra/k8s/frontend/frontend.yaml
open http://localhost:3000
```

## Ports
- Container: `3000`
- Host (Compose): `${FRONTEND_PORT:-3000}`
- NodePort (K8s): `30000`
