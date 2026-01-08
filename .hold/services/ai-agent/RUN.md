# ai-agent

Singleton control loop that polls Prometheus, builds an LLM prompt, parses/validates a JSON allocation plan, applies scale actions via Kubernetes API, and logs each decision to Postgres.

## Dependencies

### Local / Compose
None — the agent runs in no-op mode because there is no Kubernetes API to talk to.

### Kubernetes
- **Kubernetes cluster** with metrics-server (HPA needs it; see `scripts/k8s/create-cluster.sh`)
- **`ai-agent-sa` ServiceAccount** + namespace-scoped Role (in `infra/k8s/ai-agent/serviceaccount.yaml` and `infra/k8s/rbac/ai-agent-rbac.yaml`)
- **Target Deployments** that the agent is configured to manage (default: `user-service`, `product-service`, `order-service`, `payment-service`) must exist in the target namespace.

## Configuration
| Env var | Default | Purpose |
|---|---|---|
| `AI_AGENT_SCALE_INTERVAL_SECONDS` | `15` | Control-loop tick interval |
| `AI_AGENT_TARGET_NAMESPACE` | `app` | Namespace the agent watches/scales |
| `AI_AGENT_MANAGED_DEPLOYMENTS` | `user-service,product-service,order-service,payment-service` | Comma-separated deployment names |
| `AI_AGENT_MODEL` | `claude-3-5-sonnet-latest` | Anthropic model for plan generation |
| `ANTHROPIC_API_KEY` | empty | If unset, loop uses deterministic fallback plan |
| `AI_AGENT_MIN_REPLICAS` | `1` | Lower bound for validated plan replicas |
| `AI_AGENT_MAX_REPLICAS` | `10` | Upper bound for validated plan replicas |
| `LOG_LEVEL` | `INFO` | Python log level |

## Run with Docker Compose (no-op mode)
From repo root:
```bash
make up
curl http://localhost:8010/status
# Includes last snapshot, validated plan, execution status, and decision log id.
```

## Run on Kubernetes (real scaling)
Requires everything else applied first (`./scripts/k8s/apply-all.sh` handles this).
```bash
kubectl apply -f infra/k8s/ai-agent/
kubectl apply -f infra/k8s/rbac/
kubectl -n app logs -f deploy/ai-agent
kubectl -n app port-forward svc/ai-agent 8010:8000 &
curl http://localhost:8010/status
```

Decision logs are persisted in Postgres table:

```sql
CREATE TABLE IF NOT EXISTS allocation_decisions (
    id UUID PRIMARY KEY,
    timestamp TIMESTAMPTZ NOT NULL,
    snapshot JSONB NOT NULL,
    plan JSONB NOT NULL,
    degradation_level VARCHAR(20),
    executed BOOLEAN DEFAULT FALSE,
    outcome VARCHAR(50)
);
```

Verify RBAC:
```bash
kubectl -n app auth can-i patch deployments/scale \
  --as=system:serviceaccount:app:ai-agent-sa
# yes
```

## Run locally (without Docker)
With a kubeconfig pointed at a real cluster:
```bash
cd services/ai-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
KUBECONFIG=~/.kube/config AI_AGENT_TARGET_NAMESPACE=app \
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

## Tests (validator, rules, PromQL client, observer, metrics)

From `services/ai-agent` (Python **3.9+**; Docker image uses 3.11):

```bash
cd services/ai-agent
python3 -m venv .venv && source .venv/bin/activate   # optional
pip install -r requirements.txt -r requirements-dev.txt
pytest tests/ -v
```

Minimal install (if you only want the unit suite without full service deps):

```bash
pip install pytest httpx prometheus-client
PYTHONPATH=. pytest tests/ -v
```

## Ports
- Container: `8000`
- Host (Compose): `${AI_AGENT_PORT:-8010}`
- No NodePort in K8s — use `port-forward`.

## Why a singleton?
Multiple replicas without leader election would issue conflicting scale patches. HPA therefore targets the stateless `api-gateway` instead. See `docs/architecture/overview.md`.
