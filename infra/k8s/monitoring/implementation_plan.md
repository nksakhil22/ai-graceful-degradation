# monitoring — implementation plan (Person 3)

You own what runs **inside** the `monitoring` namespace: Prometheus, Grafana, OTel Collector, dashboards.

Person 1 has already:
- Created the `monitoring` namespace (`namespace.yaml`)
- Added `prometheus.io/scrape|port|path` annotations to every app pod template
- Documented the scrape convention in `README.md` (there's a ready-to-use `relabel_configs` snippet)

## Implementation steps

### 1. Prometheus
Plain manifests (no Helm needed for this scope). Files to add under `infra/k8s/monitoring/`:
- `prometheus-config.yaml` — ConfigMap with `prometheus.yml` containing:
  - `global.scrape_interval: 15s`
  - Job `app-pods` using `kubernetes_sd_configs` (role: pod, namespaces: [app]) — the `relabel_configs` from the namespace README
  - Job `kubernetes-nodes` + `kubernetes-cadvisor` if you want CPU/memory at the pod level
- `prometheus-rbac.yaml` — ServiceAccount + ClusterRole (needs cluster-wide `get/list/watch` on pods/services/endpoints) + ClusterRoleBinding
- `prometheus.yaml` — Deployment + Service (ClusterIP:9090)
- `prometheus-pvc.yaml` — 5Gi PVC for TSDB (optional; `emptyDir` is fine for demo)

Image: `prom/prometheus:v2.55.0`.

### 2. Grafana
- `grafana-config.yaml` — ConfigMap with datasource config pointing at `http://prometheus.monitoring.svc.cluster.local:9090`
- `grafana-dashboards.yaml` — ConfigMap(s) with dashboard JSON (auto-provisioned via `grafana-dashboard-provider`)
- `grafana.yaml` — Deployment + Service (NodePort 30300 for local access)
- Admin password via `grafana-secrets` in the monitoring namespace

Image: `grafana/grafana:11.2.0`.

### 3. OTel Collector (for distributed tracing)
- `otel-config.yaml` — ConfigMap with OTLP gRPC + HTTP receivers, batch processor, exporters (Tempo or Jaeger)
- `otel.yaml` — Deployment + Service (OTLP ports 4317 gRPC, 4318 HTTP)
- Tell P2 to point their FastAPI `opentelemetry-instrumentation-fastapi` exporters at `otel-collector.monitoring.svc.cluster.local:4317`

If time is tight: skip OTel in Week 1, add in Week 2.

### 4. Dashboards to build
One dashboard per theme:
| Dashboard | Panels |
|---|---|
| System Overview | DegradationLevel gauge, open breakers count, request rate, p95 latency |
| Per-Service | CPU, memory, request rate, error rate, replica count (for each of the 5 services) |
| Kafka | Consumer lag by topic, throughput, outbox size (Redis list length) |
| AI Agent | Ticks/min, plan source (LLM vs rules), actions taken, cooldown state |

### 5. Apply order
Add to `scripts/k8s/apply-all.sh` **after** `monitoring/namespace.yaml`:
```bash
kubectl apply -f "$K8S/monitoring/"
```
Or create a dedicated `scripts/k8s/apply-monitoring.sh` if you want to keep it optional.

### 6. Verify scraping works
```bash
kubectl -n monitoring port-forward svc/prometheus 9090:9090 &
open http://localhost:9090/targets
# You should see all app pods listed and UP (once P2 has added /metrics)
```

## Coordination
- **Wait for P2 end-of-Week-1** before asserting scrape is healthy — services won't have `/metrics` until then
- **Give P4 the Grafana URL** for embedding or linking from the dashboard
- **Give the ai-agent the Prometheus URL** — it's already the default (`http://prometheus.monitoring.svc.cluster.local:9090`) but confirm

## Definition of done
- `kubectl -n monitoring get pods` → prometheus + grafana + otel-collector all Running
- Prometheus `/targets` shows all app pods UP
- Grafana System Overview dashboard renders with live data
- OTel traces visible end-to-end (frontend → gateway → service → kafka)
