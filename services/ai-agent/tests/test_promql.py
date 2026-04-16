"""Prometheus instant/range query client (validation + response parsing)."""

from unittest.mock import MagicMock

from app.promql import PrometheusQueryClient, QueryResult, STANDARD_QUERIES


def _success_vector(value: str):
    return {
        "status": "success",
        "data": {"result": [{"metric": {}, "value": [1234567890.0, value]}]},
    }


def test_query_returns_value():
    client = PrometheusQueryClient(base_url="http://fake:9090")
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = _success_vector("2.5")
    client.client.get = MagicMock(return_value=resp)

    r = client.query("up")
    assert r.ok is True
    assert r.value == 2.5
    assert r.error is None


def test_query_empty_result_ok():
    client = PrometheusQueryClient(base_url="http://fake:9090")
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = {"status": "success", "data": {"result": []}}
    client.client.get = MagicMock(return_value=resp)

    r = client.query("nonexistent_metric")
    assert r.ok is True
    assert r.value is None


def test_query_rejects_empty_expr():
    client = PrometheusQueryClient(base_url="http://fake:9090")
    r = client.query("")
    assert r.ok is False
    assert "empty" in (r.error or "").lower()


def test_query_rejects_injection_chars():
    client = PrometheusQueryClient(base_url="http://fake:9090")
    r = client.query("up; drop database")
    assert r.ok is False
    assert r.error is not None


def test_query_non_success_status():
    client = PrometheusQueryClient(base_url="http://fake:9090")
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = {"status": "error"}
    client.client.get = MagicMock(return_value=resp)

    r = client.query("up")
    assert r.ok is False


def test_query_range_invalid_minutes():
    client = PrometheusQueryClient(base_url="http://fake:9090")
    r = client.query_range("up", minutes=0)
    assert r.ok is False


def test_query_range_returns_last_sample():
    client = PrometheusQueryClient(base_url="http://fake:9090")
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = {
        "status": "success",
        "data": {
            "result": [
                {
                    "values": [
                        [100.0, "1"],
                        [200.0, "4"],
                    ]
                }
            ]
        },
    }
    client.client.get = MagicMock(return_value=resp)

    r = client.query_range("up", minutes=5)
    assert r.ok is True
    assert r.value == 4.0


def test_standard_queries_keys():
    assert "gateway_error_rate_rps" in STANDARD_QUERIES
    assert "kafka_orders_lag" in STANDARD_QUERIES
