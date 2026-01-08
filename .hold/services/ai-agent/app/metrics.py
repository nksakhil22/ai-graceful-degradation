from __future__ import annotations

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

TICKS = Counter("ai_agent_ticks_total", "Total control-loop ticks")
PLAN_VALID = Counter(
    "ai_agent_plan_valid_total",
    "Plans that passed validation, by source",
    ["source"],  # llm | rules | noop
)
ACTIONS = Counter(
    "ai_agent_actions_total",
    "Actions executed by the agent",
    ["type", "outcome"],  # type: scale|degrade  outcome: applied|skipped|failed
)
LLM_LATENCY = Histogram(
    "ai_agent_llm_latency_seconds",
    "Latency of LLM planner calls in seconds",
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 20),
)
LLM_FAILURES = Counter("ai_agent_llm_failures_total", "LLM call failures or invalid outputs")
VALIDATOR_REJECTIONS = Counter(
    "ai_agent_validator_rejections_total", "Plans rejected by the validator"
)


def render() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
