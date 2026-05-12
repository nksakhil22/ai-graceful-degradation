# monitoring

Observability stack manifests for the `monitoring` namespace:

- Prometheus (`prom/prometheus:v2.55.0`)
- Grafana (`grafana/grafana:11.2.0`)
- OpenTelemetry Collector (`otel/opentelemetry-collector-contrib:0.107.0`)

The application workloads in namespace `app` are already annotated for Prometheus pod scraping.

## Helm deployment (recommended)

This repo supports Helm-based deployment using `kube-prometheus-stack`.

From repository root:

```bash
make k8s-monitoring-helm-up
```

Equivalent script:

```bash
./scripts/k8s/install-monitoring-helm.sh
```

This installs:

- Prometheus Operator + Prometheus
- Grafana (NodePort `30300`)
- Alertmanager

To uninstall:

```bash
make k8s-monitoring-helm-down
```

Prometheus targets check:

```bash
kubectl -n monitoring port-forward svc/kube-prometheus-stack-prometheus 9090:9090
open http://localhost:9090/targets
```

## Scrape annotation convention

Every service pod template in `infra/k8s/` carries:

```yaml
annotations:
  prometheus.io/scrape: "true"
  prometheus.io/port: "<container port>"
  prometheus.io/path: "/metrics"
```

This means Prometheus can discover every app pod with a single `kubernetes_sd_configs` job. Person 2 owns `/metrics` implementation inside each service.

## Ports used for scraping

| Service | Port |
|---|---|
| user-service, product-service, order-service, payment-service | 8000 |
| api-gateway | 8080 |
| ai-agent | 8000 |
| frontend | not scraped (static nginx) |

## Prometheus scrape job

```yaml
- job_name: app-pods
  kubernetes_sd_configs:
    - role: pod
      namespaces: {names: [app]}
  relabel_configs:
    - source_labels: [__meta_kubernetes_pod_annotation_prometheus_io_scrape]
      action: keep
      regex: "true"
    - source_labels: [__meta_kubernetes_pod_annotation_prometheus_io_path]
      action: replace
      target_label: __metrics_path__
      regex: (.+)
    - source_labels:
        [__address__, __meta_kubernetes_pod_annotation_prometheus_io_port]
      action: replace
      target_label: __address__
      regex: ([^:]+)(?::\d+)?;(\d+)
      replacement: $1:$2
    - source_labels: [__meta_kubernetes_pod_label_app]
      target_label: service
```

## Files in this directory

- `namespace.yaml` - `monitoring` namespace
- `prometheus-config.yaml` - Prometheus config (`prometheus.yml`)
- `prometheus-rbac.yaml` - ServiceAccount + ClusterRole + ClusterRoleBinding for Kubernetes discovery
- `prometheus-pvc.yaml` - PVC (`prometheus-data`, 5Gi)
- `prometheus.yaml` - Prometheus Deployment + Service (ClusterIP:9090)
- `grafana-config.yaml` - datasource + dashboard provider provisioning
- `grafana-dashboards.yaml` - seeded dashboard ConfigMap
- `grafana-secrets.yaml` - admin credentials
- `grafana.yaml` - Grafana Deployment + Service (NodePort:30300)
- `otel-config.yaml` - OTel collector pipeline config
- `otel.yaml` - OTel collector Deployment + Service (4317/4318)

## Deploy

From repository root:

```bash
./scripts/k8s/apply-all.sh
```

Or monitoring only:

```bash
kubectl apply -f infra/k8s/monitoring/
```

## Access

Prometheus:

```bash
kubectl -n monitoring port-forward svc/prometheus 9090:9090
```

Open `http://localhost:9090`

Grafana:

Open `http://localhost:30300`

Credentials from `grafana-secrets.yaml` (default `admin` / `admin123`).

OTel Collector receives OTLP on `otel-collector.monitoring.svc.cluster.local:4317` (gRPC) / `:4318` (HTTP).

The default manifest (`otel-config.yaml`) exports traces and logs to **debug** and **logging** exporters so the collector stays healthy without Tempo/Jaeger. When you deploy a trace backend, extend the collector config with an `otlp` exporter and add it to the `traces` / `logs` pipelines.

Pipelines configured in `otel-config.yaml`:

- `traces`: `otlp` receiver -> `memory_limiter`, `batch` -> `debug`, `logging`
- `logs`: `otlp` receiver -> `memory_limiter`, `batch` -> `debug`, `logging`

## Verify

```bash
kubectl -n monitoring get pods,svc,pvc
kubectl -n monitoring logs deploy/prometheus --tail=50
kubectl -n monitoring logs deploy/grafana --tail=50
kubectl -n monitoring logs deploy/otel-collector --tail=50
```

Collector pipeline health checks:

```bash
kubectl -n monitoring rollout restart deploy/otel-collector
kubectl -n monitoring logs deploy/otel-collector --tail=200 | rg "Exporting failed|error"
```

Prometheus targets:

```bash
kubectl -n monitoring port-forward svc/prometheus 9090:9090
open http://localhost:9090/targets
```

Expected:

- Prometheus, Grafana, and OTel pods are `Running`
- `app-pods` target group appears
- services with working `/metrics` endpoints show `UP`
