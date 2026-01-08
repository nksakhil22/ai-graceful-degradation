# AI Graceful Degradation

A microservices demo that breaks on purpose and shows an AI agent fixing it.

Five backend services (`user`, `product`, `order`, `payment` + `api-gateway`)
sit behind a circuit-breaker gateway. When something fails — kill a service,
drop Kafka, hit it with a load spike — the gateway opens breakers and serves
fallbacks (cache reads, Redis-outbox queueing, guest users). A shared
`degradation_level` (0–3) in Redis tells every service how aggressively to
shed load.

An **AI agent** (Groq / Anthropic / OpenAI-pluggable) runs a control loop
every 15s: pulls Prometheus metrics → asks the LLM for a plan → validates it →
scales Kubernetes deployments and writes the degradation level. Falls back to
deterministic rules if the LLM fails twice in a row.

A **React dashboard** visualizes all of it in real time — service health,
breaker states, Kafka lag, Redis outbox depth, AI decision log, and a failure
simulator with kill buttons for live demos.

---

## Prerequisites

| Tool | Why | Install |
|---|---|---|
| Docker (engine + Compose v2) | container runtime | https://docs.docker.com/engine/install/ |
| `make` | entry-point commands | `sudo apt install make` |
| `kind` | local Kubernetes (k8s-in-Docker) | https://kind.sigs.k8s.io/docs/user/quick-start/ |
| `kubectl` | k8s CLI | https://kubernetes.io/docs/tasks/tools/ |
| `git` | clone | preinstalled most places |

Verify:
```bash
docker version && docker compose version
kind version
kubectl version --client
```

(`k6` is optional — only needed if you want true load-test scenarios. The
dashboard's LOAD SPIKE button does the same thing from the browser.)

---

## Quickstart (Kubernetes via kind — the canonical path)

```bash
git clone https://github.com/richienguyen1/cmpe273-final-project.git
cd cmpe273-final-project

# 1. Create kind cluster + build & load all 7 images + apply manifests
make k8s-up               # ~5-8 min first run

# 2. Seed Postgres with schema + dummy data (5 users, 8 products, 4 orders, 4 payments)
./scripts/dev/init-db.sh

# 3. Open the dashboard
open http://localhost:3000
```

That's it. No port-forwards required — the frontend's nginx reverse-proxies
ai-agent, Prometheus, and Grafana through its public port:

| URL | What |
|---|---|
| http://localhost:3000 | Dashboard |
| http://localhost:3000/agent | AI agent API (`/status`, `/decisions?limit=20`, `/metrics`) |
| http://localhost:3000/prometheus/ | Prometheus UI |
| http://localhost:3000/grafana/ | Grafana (default: `admin` / `admin123`) |
| http://localhost:8080 | API gateway (`/status`, `/products/`, etc.) |

### Using a real LLM (optional, recommended)

The agent defaults to a `local` no-op planner. To run against Groq's free
tier (no credit card required — get a key at https://console.groq.com):

```bash
kubectl -n app create secret generic app-secrets \
  --from-literal=POSTGRES_USER=appuser \
  --from-literal=POSTGRES_PASSWORD=apppass \
  --from-literal=OPENAI_API_KEY=gsk_YOUR_GROQ_KEY \
  --dry-run=client -o yaml | kubectl apply -f -

# Flip provider to openai (talks to Groq's OpenAI-compatible endpoint)
kubectl -n app set env deploy/ai-agent AI_AGENT_LLM_PROVIDER=openai
```

Groq's `llama-3.1-8b-instant` is wired by default in the configmap and uses
their OpenAI-compatible endpoint. The agent reuses the OpenAI client code
unchanged.

---

## Demo scenarios

Five canned scripts in `scripts/demo/`:

| Script | What it does | Watch on dashboard |
|---|---|---|
| `01-baseline.sh` | Healthy traffic burst | All cards green, AI agent idle ticks |
| `02-product-down.sh` | Scales `product-service` to 0 | Breaker trips → red DOWN card → fallback serves cache |
| `03-kafka-down.sh` | Stops Kafka, posts 15 orders | `orders:outbox` bar climbs |
| `04-load-spike.sh` | 60s curl flood | HPA scales api-gateway; AI agent decisions appear |
| `05-recovery.sh` | Restores everything | Breakers close, level drops to 0 |

Or use the dashboard's bottom bar:
- **KILL** buttons (user/product/order/payment/kafka/postgres) — scale that
  deployment to 0
- **RESTORE ALL** — bring everything back
- **⚡ LOAD SPIKE** — 30s burst of HTTP traffic from the browser
- **📦 FLOOD ORDERS** — 30s of order POSTs (drives Kafka lag visibly)

There's also `scripts/dev/demo-consumer-lag.sh` for a narrated lag demo
with periodic sample output.

---

## Architecture

```
                          ┌──────────────┐
                          │   Browser    │
                          │  (Dashboard) │
                          └──────┬───────┘
                                 │  same-origin proxy via nginx
                ┌────────────────┼─────────────────────────┐
                ▼                ▼                         ▼
       ┌──────────────┐  ┌──────────────┐  ┌─────────────────────────┐
       │ api-gateway  │  │   ai-agent   │  │ prometheus + grafana    │
       │ (port 8080)  │  │ (ClusterIP)  │  │ (ClusterIP, via nginx)  │
       │  ├ breakers  │  │ ├ planner    │  └─────────────────────────┘
       │  ├ fallbacks │  │ ├ validator  │
       │  └ HPA-scaled│  │ └ rules eng. │
       └──────┬───────┘  └──────┬───────┘
              │                 │ Kubernetes API
              ▼                 ▼ (patch deployment/scale)
       ┌──────────────────────────────┐
       │ user · product · order ·     │
       │ payment-service              │
       └──────────────────────────────┘
              │                 │
              ▼                 ▼
        ┌──────────┐      ┌──────────┐
        │ postgres │      │  redis   │     ┌────────┐
        │ (data)   │      │ outbox + │     │ kafka  │
        │          │      │ deg_lvl  │     │(redpanda)│
        └──────────┘      └──────────┘     └────────┘
```

Key pieces:

- **Gateway** has an inline async circuit breaker (pybreaker had a
  long-standing async bug; ours is ~30 lines, asyncio-native, preserves
  pybreaker's public surface).
- **AI agent** reads metrics from Prometheus + replica state from K8s +
  outbox sizes from Redis every tick. Plans via LLM, falls back to a
  deterministic rules engine on two consecutive failures. Logs every
  decision to Postgres (`allocation_decisions` table).
- **Frontend** is React/Vite served by nginx. nginx also reverse-proxies
  the ai-agent, Prometheus, and Grafana so the demo only needs one public
  port.

---

## Deployment architecture (GCP)

A single GCE VM runs Docker, and inside Docker `kind` runs a one-node
Kubernetes cluster that holds the entire stack. Only the frontend's port
3000 is exposed publicly via the VPC firewall — every other service
(ai-agent, Prometheus, Grafana, gateway, datastores) stays ClusterIP and is
reached through the frontend's nginx reverse-proxy at same-origin paths.

![Deployment architecture](docs/GCP%20Service%20Order-2026-05-13-225931.png)

| Layer | Component |
|---|---|
| Cloud | GCP project + GCE VM (`e2-standard-4`, Ubuntu 22.04) |
| Network | VPC firewall rule `allow-3000` (TCP/3000 from `0.0.0.0/0`) |
| Host | Docker Engine |
| Cluster | `kind` (single node, control-plane + worker in one container) |
| `app` ns | frontend, api-gateway, user/product/order/payment, ai-agent, postgres, redis, kafka, HPAs |
| `monitoring` ns | prometheus, grafana, otel-collector |
| External | Groq API (`api.groq.com`) — outbound only, called by ai-agent |

The same manifests run on any conformant cluster (GKE, EKS, DOKS) — the
GCP-VM-with-kind setup is just the cheapest way to get HPA + RBAC + service
discovery working for a class demo.

---

## How the AI agent works

The agent is a 15-second control loop that observes the cluster, asks an LLM
what to do, validates the response, and executes safe actions. It's the
component that turns "graceful degradation" from a static fallback chain
into something adaptive.

### Loop (every `AI_AGENT_SCALE_INTERVAL_SECONDS` ticks)

```
observe → plan → validate → execute → record
```

1. **Observe** — `observer.build_async()` queries Prometheus for per-service
   `p95_ms`, `err_rate`, `cpu`, replica counts, and Kafka consumer lag, plus
   reads outbox sizes from Redis. The result is a snapshot dict the LLM can
   reason about. A separate fast-sampler task refreshes Kafka lag and outbox
   every 2s so the dashboard reacts in near-real-time without changing the
   planner cadence.
2. **Plan** — `planner.py` formats `prompts/plan.md` with the snapshot and
   sends it to the configured LLM (Groq via OpenAI-compatible endpoint by
   default; Anthropic and a `local` no-op stub are also wired). The prompt
   constrains output to a strict JSON schema with `degradation_level`,
   `scale[]`, `reasoning`, and `cooldown_seconds`.
3. **Validate** — `validator.py` rejects plans that violate the contract:
   replica deltas larger than ±1, deployments outside the managed allowlist,
   counts outside `[MIN_REPLICAS, MAX_REPLICAS]`, or scale actions on a
   deployment still inside its cooldown window.
4. **Execute** — valid plans are applied:
   - `scaler.py` calls the Kubernetes API (`patch deployment/scale`) for any
     scale entries.
   - `degradation_level` is written to Redis, where every backend service
     can read it.
   - Per-action cooldown TTLs are recorded in Redis so the next tick won't
     thrash the same deployment.
5. **Record** — every decision is appended to Postgres
   (`allocation_decisions` table) and exposed at `/decisions?limit=20` for
   the dashboard, plus emitted as Prometheus metrics at `/metrics`.

### Two-strike fallback

If the LLM call fails (timeout, 5xx, malformed JSON) once, the agent emits
a no-op for that tick. If it fails twice in a row, control switches to the
deterministic `rules_engine.plan()` for that tick — the rules engine
applies the same scale-up/scale-down thresholds the prompt encodes, so the
loop keeps reacting even with a dead LLM.

### What the agent can and can't do

| Can | Can't |
|---|---|
| Scale managed deployments by ±1 replicas/tick | Scale anything outside `AI_AGENT_MANAGED_DEPLOYMENTS` |
| Set `degradation_level` 0–3 in Redis | Modify ConfigMaps, Secrets, RBAC |
| Read pod/replica state via K8s API | Delete pods, evict workloads, change images |
| Be killed and restarted at will | Cause an irreversible action — every effect is bounded by cooldowns + replica caps |

The ServiceAccount + ClusterRole in `infra/k8s/rbac/` enforce these limits
at the cluster level — even a misbehaving prompt can't escape them.

### Tuning for demos vs. production

The defaults are demo-friendly: 15s cooldowns, ±1 replica per tick, scale-up
thresholds chosen to fire on the dashboard's LOAD SPIKE button within ~2
ticks. For a more conservative production-style run, raise
`AI_AGENT_ACTION_COOLDOWN_SECONDS` to 120, edit `prompts/plan.md` to require
sustained signals across multiple ticks, and lower `AI_AGENT_MAX_REPLICAS`
to a budget you can pay for.

---

## Day-to-day commands

```bash
# Restart a service after code changes
docker build -t <name>:dev services/<name>
kind load docker-image <name>:dev --name agd
kubectl -n app rollout restart deploy/<name>

# Tail logs
kubectl -n app logs -f deploy/ai-agent
kubectl -n app logs -f -l app=api-gateway --prefix       # all replicas

# Inspect state
kubectl -n app get pods,svc,hpa
kubectl -n app exec deploy/redis -- redis-cli LLEN orders:outbox
kubectl -n app exec deploy/kafka -- rpk group describe payment-service
kubectl -n app exec deploy/postgres -- psql -U appuser -d appdb -c "SELECT COUNT(*) FROM payments;"

# Tear down
make k8s-down
```

---

## AI agent configuration

The agent runs a `planner → validator → executor` loop every
`AI_AGENT_SCALE_INTERVAL_SECONDS`. The planner asks the LLM for a plan; the
validator rejects unsafe ones; the executor patches Kubernetes Deployments.
On two consecutive LLM failures the rules engine takes over. A separate
fast-sampler task updates Kafka lag and outbox sizes every 2s so the
dashboard reacts in near-real-time without changing the planner cadence.

| Variable | Default | Purpose |
|---|---|---|
| `AI_AGENT_LLM_PROVIDER` | `local` | `anthropic` \| `openai` \| `local`. `openai` works with Groq when `AI_AGENT_OPENAI_BASE_URL` points at Groq. |
| `OPENAI_API_KEY` | _unset_ | Required for `openai` (or Groq via openai-compat endpoint). |
| `AI_AGENT_OPENAI_BASE_URL` | `https://api.groq.com/openai/v1` | OpenAI-compatible endpoint URL. |
| `AI_AGENT_OPENAI_MODEL` | `llama-3.1-8b-instant` | Model name. |
| `ANTHROPIC_API_KEY` | _unset_ | Required for `anthropic`. |
| `AI_AGENT_MODEL` | `claude-3-5-sonnet-latest` | Anthropic model name. |
| `AI_AGENT_SCALE_INTERVAL_SECONDS` | `15` | Planner tick interval. |
| `AI_AGENT_MANAGED_DEPLOYMENTS` | `user-service,product-service,order-service,payment-service` | Scaling allowlist. |
| `AI_AGENT_OBSERVED_EXTRA` | `api-gateway,ai-agent` | Read-only observation set (for dashboard metrics). |
| `AI_AGENT_ACTION_COOLDOWN_SECONDS` | `15` | Per-deployment scale cooldown. Raise to 60–120 for production-style runs. |
| `AI_AGENT_DEGRADE_COOLDOWN_SECONDS` | `15` | Minimum gap between degradation-level changes. |
| `AI_AGENT_MIN_REPLICAS` | `1` | Validator lower bound. |
| `AI_AGENT_MAX_REPLICAS` | `10` | Validator upper bound. |
| `AI_AGENT_LLM_TIMEOUT_SECONDS` | `15` | LLM HTTP timeout. |

The planner's prompt lives in `services/ai-agent/app/prompts/plan.md` —
edit it to change scaling thresholds, replica delta caps, or reasoning
style.

Tuning knobs in payment-service:
| Variable | Default | Purpose |
|---|---|---|
| `PAYMENT_CONSUMER_SLOWDOWN_SECONDS` | `0.5` | Per-record artificial sleep so Kafka lag is visible during demos. Set `0` for full speed. |

---

## Testing

Testing for this project is **end-to-end and behavioral** rather than
unit-test-heavy: each script in `scripts/demo/` and `scripts/dev/` is a
reproducible test case that drives the running system into a specific
failure mode and lets you verify the dashboard + AI agent react correctly.
They run against the live `kind` cluster (or compose stack) — same code
path as a real demo, no mocks.

### Scenario tests (`scripts/demo/`)

Each script is a one-command pass/fail check. Run after `make k8s-up` +
`./scripts/dev/init-db.sh`.

| Script | Tests | Pass criteria (watch the dashboard) |
|---|---|---|
| `01-baseline.sh` | Healthy traffic burst against all services | All service cards stay green, no breakers open, AI agent emits no-op ticks |
| `02-product-down.sh` | Single-service kill → breaker + fallback | `product-service` card flips to DOWN; gateway breaker for `product` reaches OPEN; `/products` keeps returning cached data via Redis fallback |
| `03-kafka-down.sh` | Kafka outage → outbox spill | Posting 15 orders during outage drives `orders:outbox` bar above 0; consumer lag visualization populates |
| `04-load-spike.sh` | Sustained load → HPA + AI scale-up | `api-gateway` replica count climbs (HPA); AI agent decision log shows a scale-up entry; p95 latency rises then stabilizes |
| `05-recovery.sh` | Restore → breakers close, level drops | All breakers return to CLOSED, `degradation_level` falls to 0, outbox drains |

### Dev/utility scripts (`scripts/dev/`)

| Script | What it verifies |
|---|---|
| `init-db.sh` | Postgres schema applies cleanly + seed data loads (5 users, 8 products, 4 orders, 4 payments) |
| `init-topics.sh` | Kafka topics create successfully + are reachable from the cluster |
| `wait-for-deps.sh` | Liveness check — Postgres, Redis, Kafka all reachable before app starts |
| `curl-products.sh` | API gateway happy-path: `/products`, `/products/{id}`, error fallback |
| `demo-consumer-lag.sh` | Sustained order flood with periodic LAG / HWM / outbox samples — verifies consumer lag metric is wired end-to-end |
| `reset-env.sh` | Idempotent teardown + bring-up; verifies the stack survives a full reset |

### How to run the full test pass

```bash
# 1. Bring cluster up + seed data
make k8s-up
./scripts/dev/init-db.sh

# 2. Run scenarios in order (each is ~30–60s)
./scripts/demo/01-baseline.sh
./scripts/demo/02-product-down.sh
./scripts/demo/03-kafka-down.sh
./scripts/demo/04-load-spike.sh
./scripts/demo/05-recovery.sh

# 3. Optional: longer consumer-lag soak
./scripts/dev/demo-consumer-lag.sh
```

Watch http://localhost:3000 (or the GCP `<IP>:3000`) while each scenario
runs — the dashboard is the assertion surface. The AI agent's
`/decisions?limit=20` endpoint also gives you a machine-readable trail of
what the agent did during each scenario, useful for grading.

### Why no unit tests?

The interesting behavior in this project lives in the *interactions*
between services — breaker transitions depend on real HTTP failures,
outbox spill depends on a real Kafka outage, AI scaling depends on real
Prometheus metrics. Unit tests with mocks would mostly test the mocks.
The scenario scripts are the right granularity for this codebase. If you
want to add unit tests for the AI agent's validator / rules engine in
isolation, `pytest` is already in `services/ai-agent/requirements.txt` —
add a `tests/` directory under that service and they'll be picked up.

---

## Project layout

```
ai_graceful_degradation/
├── services/
│   ├── api-gateway/        # FastAPI proxy + inline async circuit breaker
│   ├── user-service/
│   ├── product-service/
│   ├── order-service/      # Postgres + Kafka producer + Redis outbox
│   ├── payment-service/    # Kafka consumer + lag sampler
│   ├── ai-agent/           # planner + validator + rules engine + executor
│   └── frontend/           # React/Vite + nginx reverse-proxy
├── infra/
│   ├── compose/            # docker-compose stack + .env files
│   └── k8s/                # manifests for kind / DOKS / GKE / etc.
│       ├── namespaces/
│       ├── configmaps/
│       ├── secrets/        # .example.yaml templates; real values gitignored
│       ├── postgres/  redis/  kafka/
│       ├── services/  gateway/  ai-agent/  frontend/
│       ├── rbac/  autoscaling/   # ai-agent SA + Role; api-gateway HPA
│       └── monitoring/     # prometheus + grafana + otel-collector
└── scripts/
    ├── k8s/                # create-cluster, build-and-load-images, apply-all
    ├── dev/                # init-db, init-topics, demo-consumer-lag, curl-products
    └── demo/               # 5 canonical failure-scenario shell scripts
```

---

## Compose-mode (alternative)

Single host, no k8s. Use for the simplest setup, but **no HPA** (compose has
no scaling concept) and the AI agent's `/sim/scale` falls back to
`docker stop`/`start` via the host Docker socket.

```bash
cp infra/compose/.env.example infra/compose/.env
ln -sf infra/compose/.env .env        # Makefile expects root .env
make up
./scripts/dev/wait-for-deps.sh
./scripts/dev/init-topics.sh
./scripts/dev/init-db.sh
open http://localhost:3000
```

Tear down: `make down` (or `make clean` to also nuke volumes).

---

## Deploying to a real cloud

The k8s path works unchanged on any conformant cluster (DOKS, GKE, EKS,
k3s on a VM, kind on a VM). Notes for cloud:

1. **Build + push images to a registry** instead of `kind load`:
   ```bash
   for s in user-service product-service order-service payment-service api-gateway ai-agent frontend; do
     docker build -t ghcr.io/you/$s:$(git rev-parse --short HEAD) services/$s
     docker push ghcr.io/you/$s:$(git rev-parse --short HEAD)
   done
   ```
   Update each `infra/k8s/*/deployment.yaml` to use the new image refs and
   change `imagePullPolicy: Never` → `IfNotPresent`.

2. **Expose the frontend.** kind maps NodePorts to host ports via its
   `extraPortMappings`; in a real cluster, switch the frontend Service to
   `LoadBalancer`, or install an Ingress controller.

3. **Secrets must be created imperatively** (don't commit them):
   ```bash
   kubectl -n app create secret generic app-secrets \
     --from-literal=POSTGRES_USER=appuser \
     --from-literal=POSTGRES_PASSWORD=$(openssl rand -hex 16) \
     --from-literal=OPENAI_API_KEY=gsk_...
   ```

4. **For a single-VM deployment**: run `kind` on the VM and follow the
   Quickstart unchanged. Cheapest hassle-free option: **Oracle Cloud Always
   Free** (4 vCPU ARM, 24 GB RAM, $0 forever) or **Hetzner CPX21** ($6/mo,
   x86_64).

The nginx reverse-proxy on the frontend means you only need to open **one
public port (3000)** — ai-agent, Prometheus, and Grafana stay ClusterIP and
are reached at `/agent/*`, `/prometheus/`, and `/grafana/` respectively.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `kafka_lag` stays 0 on dashboard | `PAYMENT_CONSUMER_SLOWDOWN_SECONDS=0.5` is set in code; need to flood faster than ~2 rps |
| AI agent card says DEGRADED — redis disconnected | `kubectl -n app rollout restart deploy/ai-agent` (startup race; the in-memory reconnect logic now auto-heals but a fresh pod is fastest) |
| Kill buttons do nothing | Hard-refresh the dashboard (Ctrl-Shift-R) to pick up the latest bundle |
| Order POSTs return 503 | DB schema missing → run `./scripts/dev/init-db.sh` |
| Prometheus shows no `container_*` metrics | cAdvisor scrape requires `nodes/metrics` RBAC — already in `prometheus-rbac.yaml`, but verify it's applied |
| Gateway 503 with "deployment not managed" on kill | kafka/postgres/redis are simulator-only; widen via `SIM_ALLOWED_INFRA` in `services/ai-agent/app/main.py` |

---

## License

MIT-equivalent (school project). Don't run it in production unless you
replace the `allow_origins=["*"]` CORS and add auth to `/sim/scale`.
