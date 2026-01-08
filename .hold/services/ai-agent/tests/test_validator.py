"""Plan validation (bounds, managed deployments, cooldowns)."""

import pytest

from app.validator import ValidationError, validate_plan

MANAGED = {"user-service", "product-service", "order-service", "payment-service"}


def test_validate_plan_minimal_ok():
    out = validate_plan(
        {"degradation_level": 1, "scale": [], "reasoning": "ok"},
        MANAGED,
        min_replicas=1,
        max_replicas=10,
    )
    assert out["degradation_level"] == 1
    assert out["scale"] == []
    assert 30 <= out["cooldown_seconds"] <= 300


def test_validate_plan_scale_ok():
    out = validate_plan(
        {
            "degradation_level": 0,
            "scale": [{"deployment": "user-service", "replicas": 3}],
            "cooldown_seconds": 45,
        },
        MANAGED,
        1,
        10,
    )
    assert out["scale"] == [{"deployment": "user-service", "replicas": 3}]
    assert out["cooldown_seconds"] == 45  # clamped floor is 30, 45 stays


def test_validate_plan_clamps_cooldown_high():
    out = validate_plan(
        {"degradation_level": 0, "scale": [], "cooldown_seconds": 999},
        MANAGED,
        1,
        10,
    )
    assert out["cooldown_seconds"] == 300


def test_validate_plan_rejects_bad_level():
    with pytest.raises(ValidationError, match="out of range"):
        validate_plan({"degradation_level": 4, "scale": []}, MANAGED, 1, 10)


def test_validate_plan_rejects_unmanaged_deployment():
    with pytest.raises(ValidationError, match="not managed"):
        validate_plan(
            {"degradation_level": 0, "scale": [{"deployment": "api-gateway", "replicas": 2}]},
            MANAGED,
            1,
            10,
        )


def test_validate_plan_rejects_replicas_out_of_bounds():
    with pytest.raises(ValidationError, match="out of bounds"):
        validate_plan(
            {"degradation_level": 0, "scale": [{"deployment": "user-service", "replicas": 0}]},
            MANAGED,
            1,
            10,
        )


def test_validate_plan_rejects_too_many_scale_entries():
    scale = [
        {"deployment": "user-service", "replicas": 2},
        {"deployment": "product-service", "replicas": 2},
        {"deployment": "order-service", "replicas": 2},
        {"deployment": "payment-service", "replicas": 2},
    ]
    with pytest.raises(ValidationError, match="too many scale"):
        validate_plan({"degradation_level": 0, "scale": scale}, MANAGED, 1, 10)


def test_validate_plan_rejects_duplicate_deployment():
    with pytest.raises(ValidationError, match="duplicate"):
        validate_plan(
            {
                "degradation_level": 0,
                "scale": [
                    {"deployment": "user-service", "replicas": 2},
                    {"deployment": "user-service", "replicas": 3},
                ],
            },
            MANAGED,
            1,
            10,
        )


def test_validate_plan_rejects_active_cooldown():
    with pytest.raises(ValidationError, match="cooldown"):
        validate_plan(
            {"degradation_level": 0, "scale": [{"deployment": "user-service", "replicas": 3}]},
            MANAGED,
            1,
            10,
            cooldowns={"user-service": 30.0},
        )


def test_validate_plan_not_dict():
    with pytest.raises(ValidationError, match="must be an object"):
        validate_plan([], MANAGED, 1, 10)  # type: ignore[arg-type]
