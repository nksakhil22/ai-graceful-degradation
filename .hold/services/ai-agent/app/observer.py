from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from .promql import PrometheusQueryClient

log = logging.getLogger("ai-agent.observer")


# Most services follow the `{name_with_underscores}_requests_total` convention.
# A few don't — the api-gateway uses the shorter `gateway_*` prefix. Map them
# here so the observer's queries actually hit the right series.
_METRIC_PREFIX_OVERRIDES = {
    "api-gateway": "gateway",
}


def _per_service_queries(deployment: str) -> dict[str, str]:
    """
    PromQL aligned with prometheus_client metrics emitted by each FastAPI service:
      {prefix}_requests_total{endpoint,status} and {prefix}_request_seconds_bucket{endpoint}
    where prefix is the deployment name with hyphens replaced by underscores
    (e.g. user-service -> user_service), unless overridden above.
    """
    prefix = _METRIC_PREFIX_OVERRIDES.get(deployment, deployment.replace("-", "_"))
    # api-gateway's latency histogram is `gateway_upstream_latency_seconds`,
    # not the conventional `{prefix}_request_seconds`. Override the bucket
    # name explicitly so its p95 actually resolves.
    p95_bucket = (
        "gateway_upstream_latency_seconds_bucket"
        if deployment == "api-gateway"
        else f"{prefix}_request_seconds_bucket"
    )
    return {
        "p95_seconds": (
            f"histogram_quantile(0.95, sum(rate({p95_bucket}[1m])) by (le))"
        ),
        "error_rate": (
            f'sum(rate({prefix}_requests_total{{status!~"2.."}}[1m]))'
            f" / clamp_min(sum(rate({prefix}_requests_total[1m])), 1e-9)"
        ),
        "cpu_cores": (
            'sum(rate(container_cpu_usage_seconds_total{namespace="app",pod=~"'
            + deployment
            + '-.*",container!="",container!="POD"}[1m]))'
        ),
        # working-set bytes is the kernel's "actively used" memory measure
        # (RSS + active page cache). Sum across the pod's containers.
        "mem_bytes": (
            'sum(container_memory_working_set_bytes{namespace="app",pod=~"'
            + deployment
            + '-.*",container!="",container!="POD"})'
        ),
    }


class Observer:
    """
    Assemble the per-tick observation snapshot used as planner input.

    Shape (per spec §2):
      { "ts", "services": {name: {p95_ms, err_rate, cpu, replicas, ready}},
        "kafka_lag": {topic: n}, "degradation_level": int }
    """

    def __init__(
        self,
        prom: PrometheusQueryClient,
        managed: set[str],
        get_deployment_state,
        get_degradation_level,
        get_queue_sizes=None,
    ):
        self.prom = prom
        self.managed = managed
        self._get_deployment_state = get_deployment_state  # () -> list[{name, replicas, ready}]
        self._get_degradation_level = get_degradation_level  # () -> int
        self._get_queue_sizes = get_queue_sizes  # async () -> {orders_outbox, orders_pending}

    def build(self) -> dict[str, Any]:
        deployments = self._get_deployment_state() or []
        dep_index = {
            str(d.get("name")): {
                "replicas": int(d.get("replicas") or 0),
                "ready": int(d.get("ready") or 0),
            }
            for d in deployments
            if isinstance(d, dict) and d.get("name")
        }

        services: dict[str, dict[str, Any]] = {}
        for name in sorted(self.managed):
            qs = _per_service_queries(name)
            p95 = self.prom.query(qs["p95_seconds"]).value
            err = self.prom.query(qs["error_rate"]).value
            cpu = self.prom.query(qs["cpu_cores"]).value
            mem = self.prom.query(qs["mem_bytes"]).value
            base = dep_index.get(name, {"replicas": 0, "ready": 0})
            services[name] = {
                "replicas": base["replicas"],
                "ready": base["ready"],
                "p95_ms": round(p95 * 1000, 1) if p95 is not None else None,
                "err_rate": round(err, 4) if err is not None else None,
                "cpu": round(cpu, 3) if cpu is not None else None,
                "mem_bytes": int(mem) if mem is not None else None,
            }

        kafka_orders = self.prom.query('sum(kafka_consumer_lag{topic="orders"})').value
        kafka_payments = self.prom.query('sum(kafka_consumer_lag{topic="payments"})').value
        kafka_lag = {
            "orders": int(kafka_orders) if kafka_orders is not None else None,
            "payments": int(kafka_payments) if kafka_payments is not None else None,
        }

        return {
            "ts": datetime.now(timezone.utc).isoformat(),
            "services": services,
            "kafka_lag": kafka_lag,
            "outbox": {"orders_outbox": 0, "orders_pending": 0},
            "degradation_level": int(self._get_degradation_level() or 0),
        }

    async def build_async(self) -> dict[str, Any]:
        """
        Same as build() but also fills the `outbox` field by calling the
        async queue-size getter (Redis LLEN). Falls back to zeros if the
        getter isn't wired or fails.
        """
        snapshot = self.build()
        if self._get_queue_sizes is not None:
            try:
                snapshot["outbox"] = await self._get_queue_sizes()
            except Exception:
                pass
        return snapshot
