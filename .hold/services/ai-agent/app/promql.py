from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Any

import httpx


DEFAULT_PROM_URL = os.getenv(
    "PROMETHEUS_URL",
    "http://prometheus.monitoring.svc.cluster.local:9090",
).rstrip("/")


STANDARD_QUERIES = {
    "gateway_error_rate_rps": 'sum(rate(gateway_requests_total{status=~"error|fallback|5.."}[1m]))',
    "gateway_latency_p95_seconds": "histogram_quantile(0.95, sum(rate(gateway_upstream_latency_seconds_bucket[1m])) by (le))",
    "kafka_orders_lag": 'sum(kafka_consumer_lag{topic="orders"})',
    "app_cpu_cores_rps": 'sum(rate(container_cpu_usage_seconds_total{namespace="app"}[1m]))',
}


@dataclass
class QueryResult:
    ok: bool
    value: float | None
    error: str | None = None


class PrometheusQueryClient:
    """
    Small Prometheus query client with defensive validation and parsing.
    """

    def __init__(self, base_url: str = DEFAULT_PROM_URL, timeout_seconds: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(timeout=timeout_seconds)

    def _validate_expr(self, expr: str) -> str | None:
        if not expr or not expr.strip():
            return "expression is empty"
        if len(expr) > 2000:
            return "expression too long"
        blocked = [";", "\n", "\r"]
        if any(b in expr for b in blocked):
            return "expression contains forbidden characters"
        return None

    def _validate_range(self, minutes: int) -> str | None:
        if minutes < 1 or minutes > 120:
            return "minutes must be between 1 and 120"
        return None

    def _safe_float(self, raw: Any) -> float | None:
        try:
            value = float(raw)
            if math.isnan(value) or math.isinf(value):
                return None
            return value
        except (TypeError, ValueError):
            return None

    def query(self, expr: str) -> QueryResult:
        err = self._validate_expr(expr)
        if err:
            return QueryResult(ok=False, value=None, error=err)

        try:
            resp = self.client.get(
                f"{self.base_url}/api/v1/query",
                params={"query": expr},
            )
            resp.raise_for_status()
            payload = resp.json()
        except Exception as e:
            return QueryResult(ok=False, value=None, error=f"request failed: {e}")

        if payload.get("status") != "success":
            return QueryResult(ok=False, value=None, error=f"prometheus status={payload.get('status')}")

        data = payload.get("data", {})
        result = data.get("result", [])
        if not result:
            return QueryResult(ok=True, value=None, error=None)

        vector = result[0].get("value")
        if not isinstance(vector, list) or len(vector) < 2:
            return QueryResult(ok=False, value=None, error="unexpected vector format")

        numeric = self._safe_float(vector[1])
        if numeric is None:
            return QueryResult(ok=False, value=None, error="non-numeric value")
        return QueryResult(ok=True, value=numeric, error=None)

    def query_range(self, expr: str, minutes: int) -> QueryResult:
        expr_err = self._validate_expr(expr)
        if expr_err:
            return QueryResult(ok=False, value=None, error=expr_err)
        range_err = self._validate_range(minutes)
        if range_err:
            return QueryResult(ok=False, value=None, error=range_err)

        step_seconds = max(15, min(60, minutes * 5))
        end = int(__import__("time").time())
        start = end - (minutes * 60)
        try:
            resp = self.client.get(
                f"{self.base_url}/api/v1/query_range",
                params={
                    "query": expr,
                    "start": start,
                    "end": end,
                    "step": step_seconds,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
        except Exception as e:
            return QueryResult(ok=False, value=None, error=f"request failed: {e}")

        if payload.get("status") != "success":
            return QueryResult(ok=False, value=None, error=f"prometheus status={payload.get('status')}")

        data = payload.get("data", {})
        result = data.get("result", [])
        if not result:
            return QueryResult(ok=True, value=None, error=None)

        series = result[0].get("values", [])
        if not isinstance(series, list) or not series:
            return QueryResult(ok=False, value=None, error="unexpected range format")

        last = series[-1]
        if not isinstance(last, list) or len(last) < 2:
            return QueryResult(ok=False, value=None, error="unexpected sample format")

        numeric = self._safe_float(last[1])
        if numeric is None:
            return QueryResult(ok=False, value=None, error="non-numeric value")
        return QueryResult(ok=True, value=numeric, error=None)

    def validate_standard_queries(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for name, expr in STANDARD_QUERIES.items():
            point = self.query(expr)
            window = self.query_range(expr, minutes=5)
            out[name] = {
                "expr": expr,
                "query_ok": point.ok,
                "query_value": point.value,
                "query_error": point.error,
                "range_ok": window.ok,
                "range_value": window.value,
                "range_error": window.error,
            }
        return out
