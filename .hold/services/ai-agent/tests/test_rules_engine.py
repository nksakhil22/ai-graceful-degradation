"""Deterministic rules fallback (latency / error-driven signals)."""

from app.rules import RulesEngine


def test_rules_scale_up_on_high_p95():
    eng = RulesEngine(min_replicas=1, max_replicas=10)
    snap = {
        "degradation_level": 0,
        "services": {
            "user-service": {
                "replicas": 2,
                "p95_ms": 600.0,
                "err_rate": 0.0,
                "cpu": 0.5,
            },
        },
    }
    plan = eng.plan(snap, reason="test")
    assert any(
        a["deployment"] == "user-service" and a["replicas"] == 3 for a in plan["scale"]
    )


def test_rules_no_scale_when_at_max_replicas():
    eng = RulesEngine(min_replicas=1, max_replicas=2)
    snap = {
        "degradation_level": 0,
        "services": {
            "user-service": {
                "replicas": 2,
                "p95_ms": 900.0,
                "err_rate": 0.0,
                "cpu": 0.5,
            },
        },
    }
    plan = eng.plan(snap, reason="test")
    assert plan["scale"] == []


def test_rules_scale_down_on_low_cpu():
    eng = RulesEngine(min_replicas=1, max_replicas=10)
    snap = {
        "degradation_level": 0,
        "services": {
            "user-service": {
                "replicas": 3,
                "p95_ms": 10.0,
                "err_rate": 0.0,
                "cpu": 0.1,
            },
        },
    }
    plan = eng.plan(snap, reason="test")
    assert {"deployment": "user-service", "replicas": 2} in [
        dict(x) for x in plan["scale"]
    ]


def test_rules_high_error_rate_raises_degradation_signal():
    eng = RulesEngine(min_replicas=1, max_replicas=10)
    snap = {
        "degradation_level": 0,
        "services": {
            "user-service": {
                "replicas": 2,
                "p95_ms": 10.0,
                "err_rate": 0.15,
                "cpu": 0.5,
            },
        },
    }
    plan = eng.plan(snap, reason="test")
    assert plan["degradation_level"] >= 1
    assert "rules-fallback:test" in plan["reasoning"]


def test_rules_empty_services():
    eng = RulesEngine(min_replicas=1, max_replicas=10)
    plan = eng.plan({"degradation_level": 1, "services": {}}, reason="empty")
    assert plan["scale"] == []
    assert plan["degradation_level"] == 1
