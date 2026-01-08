# Architecture overview

## Components
- **Backend services**: `user-service`, `product-service`, `order-service`, `payment-service` — FastAPI, each exposes `/health/live` and `/health/ready`.
- **API Gateway**: async reverse proxy (`httpx`) that forwards `/<service>/...` to the right backend.
- **AI Agent**: singleton controller that observes Deployments via the K8s API and scales them. Local dev falls back to a no-op mode so the loop is still exercised.
- **Frontend**: static HTML served by nginx; talks to the gateway.
- **Shared infra**: Postgres, Redis, Redpanda (Kafka-compatible).

## Why the AI agent is a singleton
Multiple replicas would issue conflicting scale patches without leader election. HPA therefore targets the stateless `api-gateway` instead; the AI agent makes higher-level graceful-degradation decisions from a single replica.

## Config layering
- `app-config` ConfigMap holds non-sensitive env (hostnames, URLs, intervals).
- `app-secrets` Secret holds DB credentials.
- Every service loads them via `envFrom`, so the variable names stay consistent with Compose.

## RBAC
`ai-agent-sa` is bound to a **namespace-scoped Role** granting only:
- `get/list/watch` on deployments, pods, services
- `get/update/patch` on `deployments/scale`

No cluster-admin, no cluster-wide grants.
