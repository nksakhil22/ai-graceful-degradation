"""Observer snapshot shape and PromQL string alignment with service metrics."""

from app.observer import Observer, _per_service_queries
from app.promql import QueryResult


class _FakeProm:
    """Returns fixed values so Observer.build() is deterministic."""

    def query(self, expr: str) -> QueryResult:
        if "histogram_quantile" in expr and "kafka" not in expr.lower():
            return QueryResult(ok=True, value=0.05, error=None)  # 50ms p95
        if "requests_total" in expr and "status" in expr:
            return QueryResult(ok=True, value=0.01, error=None)
        if "container_cpu_usage" in expr:
            return QueryResult(ok=True, value=0.1, error=None)
        if "memory_working_set" in expr or "working_set" in expr:
            return QueryResult(ok=True, value=1.5e8, error=None)
        if 'kafka_consumer_lag' in expr and "orders" in expr:
            return QueryResult(ok=True, value=42.0, error=None)
        if 'kafka_consumer_lag' in expr and "payments" in expr:
            return QueryResult(ok=True, value=7.0, error=None)
        return QueryResult(ok=True, value=0.0, error=None)


def test_per_service_queries_user_service_uses_underscore_prefix():
    q = _per_service_queries("user-service")
    assert "user_service_request_seconds_bucket" in q["p95_seconds"]
    assert "user_service_requests_total" in q["error_rate"]
    assert "user-service" in q["cpu_cores"]


def test_per_service_queries_api_gateway_uses_gateway_prefix():
    q = _per_service_queries("api-gateway")
    assert "gateway_upstream_latency_seconds_bucket" in q["p95_seconds"]
    assert "gateway_requests_total" in q["error_rate"]


def test_observer_build_shape():
    prom = _FakeProm()
    obs = Observer(
        prom=prom,
        managed={"user-service", "payment-service"},
        get_deployment_state=lambda: [
            {"name": "user-service", "replicas": 2, "ready": 2},
            {"name": "payment-service", "replicas": 1, "ready": 1},
        ],
        get_degradation_level=lambda: 1,
    )
    snap = obs.build()
    assert snap["degradation_level"] == 1
    assert "ts" in snap
    assert set(snap["services"].keys()) == {"payment-service", "user-service"}
    assert snap["kafka_lag"]["orders"] == 42
    assert snap["kafka_lag"]["payments"] == 7
    u = snap["services"]["user-service"]
    assert u["replicas"] == 2
    assert u["ready"] == 2
    assert u["p95_ms"] == 50.0
    assert "outbox" in snap
