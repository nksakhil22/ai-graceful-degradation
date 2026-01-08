# ai-agent — implementation plan (Person 3)

Control loop: **pull metrics → build prompt → LLM plan → validate → execute (K8s + DegradationLevel) → log decision**.

Current state: observer-only loop with a working `Scaler` that can read Deployments and patch replicas. You'll extend it into a full decision maker.

## Dependencies (already scaffolded by P1)
- `ai-agent-sa` ServiceAccount + namespace-scoped RBAC (`get/list/watch` on deployments/pods, `patch` on deployments/scale)
- K8s cluster with metrics-server
- `AI_AGENT_TARGET_NAMESPACE`, `AI_AGENT_MANAGED_DEPLOYMENTS`, `AI_AGENT_SCALE_INTERVAL_SECONDS` env vars

You need from P2:
- Prometheus metrics on every service (end of Week 1 target)

You need from your own monitoring stack:
- Prometheus reachable at `http://prometheus.monitoring.svc.cluster.local:9090`

## Implementation steps

### 1. Prometheus query client (`app/promql.py`)
```python
async def query(expr: str) -> float | None: ...
async def query_range(expr: str, minutes: int) -> list[(ts, val)]: ...
```
Queries you'll want:
- `rate(gateway_requests_total{status=~"5.."}[1m])` — error rate
- `histogram_quantile(0.95, rate(gateway_upstream_latency_seconds_bucket[1m]))` — p95 latency
- `kafka_consumer_lag{topic="orders"}` — queue depth
- `rate(container_cpu_usage_seconds_total{namespace="app"}[1m])` — CPU per pod

### 2. Observation builder (`app/observer.py`)
Each tick, assemble a compact JSON snapshot:
```json
{
  "ts": "...",
  "services": {
    "user-service":    {"replicas": 1, "p95_ms": 45, "err_rate": 0.01, "cpu": 0.3},
    "product-service": {...},
    ...
  },
  "kafka_lag": {"orders": 12, "payments": 0},
  "degradation_level": 0
}
```

### 3. LLM planner (`app/planner.py`)
- Provider pluggable: OpenAI / Anthropic / local (env-selected)
- Prompt template in `app/prompts/plan.md` with: system rules, the observation JSON, allowed actions, output schema
- **Output schema** — enforce this strictly:
```json
{
  "reasoning": "string",
  "degradation_level": 0|1|2|3,
  "scale": [{"deployment": "...", "replicas": N}],
  "cooldown_seconds": 60
}
```
- Use `response_format=json_object` or a pydantic parser

### 4. Plan validator (`app/validator.py`)
Before executing, reject plans that:
- Name deployments outside `AI_AGENT_MANAGED_DEPLOYMENTS`
- Set replicas outside `[1, 10]`
- Change more than 3 deployments in one tick
- Repeat an action within the cooldown window

### 5. Rules-based fallback (`app/rules.py`)
If LLM fails or returns invalid JSON twice in a row, fall back to deterministic rules:
```
if p95 > 500ms and replicas < max: scale up by 1
if cpu > 80% for 2 minutes: scale up by 1
if cpu < 20% and replicas > 1: scale down by 1
if error_rate > 10%: degradation_level += 1
```
This guarantees the demo keeps working even if the LLM is down.

### 6. Executor (extends existing `Scaler`)
The existing `scale()` method handles replica patches. Add:
- `set_degradation_level(n)` → write to Redis key `system:degradation_level`
- Emit a Redis Pub/Sub event `degradation_changes`

### 7. Decision log (Postgres)
Table `ai_decisions (id serial, ts, observation jsonb, plan jsonb, executed bool, outcome text)`.
Write every tick — **this is P4's data source for the dashboard** (critical dependency).

### 8. Cooldown + rate limit
- Don't scale the same deployment more than once per 60s
- Don't change degradation level more than once per 30s
- Persist last-action timestamps in Redis so restarts don't reset the cooldown

### 9. Metrics on the agent itself
```
ai_agent_ticks_total
ai_agent_plan_valid_total{source="llm|rules"}
ai_agent_actions_total{type="scale|degrade"}
ai_agent_llm_latency_seconds
```

### 10. `/metrics` + richer `/status`
Extend current `/status` to include: last plan, last decision, validator rejections, cooldown state.

## Run

### Locally (no-op mode, no LLM)
```bash
make up
curl http://localhost:8010/status
```

### On K8s (full loop)
```bash
make k8s-up
kubectl -n app port-forward svc/ai-agent 8010:8000 &
kubectl -n app logs -f deploy/ai-agent
```

### With an LLM
Add secret `OPENAI_API_KEY` (or `ANTHROPIC_API_KEY`) into `app-secrets` and reference it via `envFrom` — the Deployment already pulls from `app-secrets`.

## Definition of done
- Prometheus queries return numbers
- A tick produces a plan, validates it, and either scales or updates degradation level
- Decision row appears in Postgres for every tick
- Killing Prometheus → agent falls back to rules-based plans
- Invalid LLM output → rejected by validator, rules fallback used

## Current validation notes
- `app/promql.py` now provides guarded `query()` and `query_range()` helpers with:
  - expression input validation (empty/length/forbidden separators)
  - bounded range validation (`minutes` in 1..120)
  - safe numeric parsing (rejects NaN/Inf/non-numeric samples)
- `Scaler.tick()` runs `validate_standard_queries()` each cycle and includes the result in `/status` under `prometheus_query_validation`.
