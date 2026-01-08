from __future__ import annotations

from typing import Any

MAX_SCALE_ENTRIES = 3
ALLOWED_LEVELS = {0, 1, 2, 3}


class ValidationError(Exception):
    pass


def validate_plan(
    plan: dict[str, Any],
    managed: set[str],
    min_replicas: int,
    max_replicas: int,
    cooldowns: dict[str, float] | None = None,
) -> dict[str, Any]:
    """
    Strict validation per implementation_plan.md §4.

    Rejects plans that:
      - have malformed shape
      - reference a deployment outside `managed`
      - set replicas outside `[min_replicas, max_replicas]`
      - change more than 3 deployments in one tick
      - repeat an action while its cooldown is still active

    `cooldowns` is an optional map {deployment_name: remaining_seconds}. Entries
    with remaining > 0 cause that scale action to be rejected.
    """
    if not isinstance(plan, dict):
        raise ValidationError("plan must be an object")

    # ----- degradation_level: int in {0,1,2,3} -----
    raw_level = plan.get("degradation_level", 0)
    try:
        level = int(raw_level)
    except (TypeError, ValueError):
        raise ValidationError(f"degradation_level not an int: {raw_level!r}")
    if level not in ALLOWED_LEVELS:
        raise ValidationError(f"degradation_level out of range: {level}")

    # ----- scale: list, ≤3 entries -----
    raw_scale = plan.get("scale", [])
    if not isinstance(raw_scale, list):
        raise ValidationError("scale must be a list")
    if len(raw_scale) > MAX_SCALE_ENTRIES:
        raise ValidationError(
            f"too many scale entries: {len(raw_scale)} > {MAX_SCALE_ENTRIES}"
        )

    validated_scale: list[dict[str, Any]] = []
    seen: set[str] = set()
    cooldowns = cooldowns or {}
    for item in raw_scale:
        if not isinstance(item, dict):
            raise ValidationError("scale entries must be objects")
        deployment = str(item.get("deployment", "")).strip()
        if not deployment:
            raise ValidationError("deployment is required")
        if deployment not in managed:
            raise ValidationError(f"deployment not managed: {deployment}")
        if deployment in seen:
            raise ValidationError(f"duplicate deployment in plan: {deployment}")
        seen.add(deployment)
        try:
            replicas = int(item.get("replicas"))
        except (TypeError, ValueError):
            raise ValidationError(f"replicas not an int for {deployment}")
        if replicas < min_replicas or replicas > max_replicas:
            raise ValidationError(
                f"replicas for {deployment} out of bounds: {replicas}"
            )
        remaining = cooldowns.get(deployment, 0.0)
        if remaining and remaining > 0:
            raise ValidationError(
                f"deployment {deployment} in cooldown ({int(remaining)}s remaining)"
            )
        validated_scale.append({"deployment": deployment, "replicas": replicas})

    # ----- cooldown_seconds (optional, clamp) -----
    raw_cd = plan.get("cooldown_seconds", 60)
    try:
        cd = int(raw_cd)
    except (TypeError, ValueError):
        cd = 60
    cd = max(15, min(300, cd))

    return {
        "degradation_level": level,
        "scale": validated_scale,
        "reasoning": str(plan.get("reasoning", ""))[:500],
        "cooldown_seconds": cd,
    }
