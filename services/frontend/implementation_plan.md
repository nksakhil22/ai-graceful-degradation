# frontend — implementation plan (Person 4)

Owns the React status dashboard **and** end-to-end integration + demo scenarios.

Current state: static `index.html` served by nginx with buttons that hit the gateway. You'll replace it with a React app.

## Dependencies / contracts you consume

| Source | Endpoint | Gives you |
|---|---|---|
| api-gateway (P2) | `GET /status` | DegradationLevel, breaker states, active fallbacks |
| each service (P2) | `GET /health/ready` | per-service health |
| ai-agent (P3) | `GET /status` | last decision, plan source (LLM/rules), cooldown |
| Postgres (via a small backend read endpoint, see note) | `ai_decisions` | AI decision log history |

**Note on the decision log**: you can't query Postgres directly from the browser. Either (a) ask P3 to expose `GET /decisions?limit=N` on the ai-agent, or (b) add a thin read-only endpoint to the gateway. Option (a) is cleaner — negotiate with P3 in Week 2.

## Implementation steps

### 1. Replace static frontend with React
```bash
cd services/frontend
npm create vite@latest app -- --template react-ts
# move src/ up, keep nginx.conf serving the dist/ output
```

Update the Dockerfile to a two-stage build:
```dockerfile
FROM node:22-alpine AS build
WORKDIR /app
COPY app/package*.json ./
RUN npm ci
COPY app/ ./
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 3000
```

### 2. Components to build
| Component | Purpose |
|---|---|
| `<DegradationBadge>` | Big coloured banner — green/yellow/orange/red for level 0/1/2/3 |
| `<ServiceHealthGrid>` | Card per service: name, replicas, status, p95 latency, breaker state |
| `<BreakerIndicator>` | Small pill — closed/half-open/open, with failure count |
| `<AIDecisionLog>` | Scrolling list of last 20 AI decisions with reasoning + action |
| `<FailureSimulator>` | Buttons to kill/resurrect services (for the demo) |
| `<KafkaQueueChart>` | Sparkline of consumer lag |

### 3. Data fetching
Use React Query (`@tanstack/react-query`) with:
- `/status` from gateway: refetch every 2s
- `/status` from ai-agent: refetch every 5s
- `/decisions` from ai-agent: refetch every 5s
- Per-service `/health/ready`: only on demand or on breaker open

### 4. Configure gateway URL
The built bundle should read it from runtime env. Simplest: have nginx replace a placeholder on startup:
```sh
# docker-entrypoint.d/10-config.sh
sed -i "s|__API_GATEWAY_URL__|${API_GATEWAY_URL:-http://localhost:8080}|g" /usr/share/nginx/html/assets/*.js
```
Or just hit `window.location.hostname:8080` as the static page does today.

### 5. Failure simulator
Two options:
- **Local/Compose**: expose a small helper endpoint on the gateway like `POST /sim/kill/{service}` that calls `docker stop` via the Docker socket (gated behind `ENVIRONMENT=local`)
- **K8s**: button hits ai-agent at `POST /sim/scale/{deployment}?replicas=0` — reuse the existing scaler

Recommend the K8s path for the demo — cleaner and actually uses the agent's RBAC.

### 6. Demo scenarios (`scripts/demo/`)
Scriptable `.sh` files that drive a narrated demo. One per scenario:

| Scenario | Steps |
|---|---|
| `01-baseline.sh` | Send healthy traffic, show green dashboard |
| `02-product-down.sh` | Kill product-service, watch breaker open, fallback to cache, degradation → 1 |
| `03-kafka-down.sh` | Kill Kafka, watch orders queue into Redis outbox, show lag spike |
| `04-load-spike.sh` | Fire k6 stress test, watch HPA scale gateway, watch AI agent scale backends |
| `05-recovery.sh` | Restore everything, watch breakers close, degradation → 0 |

Use `./scripts/loadtest/` tooling that P1 already wrote.

### 7. Integration work (your other hat)
You're the backstop. Weekly checkpoints:
- **End of Week 1**: can you hit every service's `/health/ready` and gateway `/status` from the dashboard? If no → file issues on P2/P1.
- **End of Week 2**: can you render breaker state changes in real time when you kill a service?
- **End of Week 3**: is the AI decision log flowing from Postgres → ai-agent `/decisions` → dashboard? If not → escalate to P3 immediately.
- **Week 4**: the full 5-scenario demo runs cleanly end-to-end twice in a row.

### 8. Docs you own
- `docs/demo.md` — how to run the demo, what to say at each step
- `docs/architecture/overview.md` already exists from P1 — extend it with a system diagram (Mermaid or hand-drawn PNG)

## Run

### Dev loop (after switching to React)
```bash
cd services/frontend/app
npm install
npm run dev   # http://localhost:5173, proxying to localhost:8080
```

### In Compose (production-like)
```bash
make up
open http://localhost:3000
```

### In K8s
```bash
make k8s-up
open http://localhost:3000   # via NodePort 30000
```

## Definition of done
- Dashboard renders live data from gateway + agent
- Killing a backend causes visible breaker state change within 5s
- AI decision log populates in real time
- All 5 demo scenarios run end-to-end from shell scripts
- README section added to the root with a screenshot + "how the demo works"
