from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import httpx

log = logging.getLogger("ai-agent.planner")

PROVIDER = os.getenv("AI_AGENT_LLM_PROVIDER", "anthropic").lower()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("AI_AGENT_MODEL", "claude-3-5-sonnet-latest")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("AI_AGENT_OPENAI_MODEL", "gpt-4o-mini")
# OpenAI-compatible base URL — supports Groq, OpenRouter, Together, vLLM, etc.
# Default is OpenAI's own endpoint; override to point at a free-tier provider.
OPENAI_BASE_URL = os.getenv(
    "AI_AGENT_OPENAI_BASE_URL", "https://api.openai.com/v1"
).rstrip("/")
LLM_TIMEOUT_SECONDS = float(os.getenv("AI_AGENT_LLM_TIMEOUT_SECONDS", "15"))

_PROMPT_TEMPLATE_PATH = Path(__file__).parent / "prompts" / "plan.md"


class PlannerError(Exception):
    pass


def _load_template() -> str:
    try:
        return _PROMPT_TEMPLATE_PATH.read_text()
    except OSError as e:
        raise PlannerError(f"prompt template missing: {e}")


def render_prompt(snapshot: dict[str, Any], managed: set[str], min_r: int, max_r: int) -> str:
    template = _load_template()
    return (
        template.replace("{snapshot}", json.dumps(snapshot, separators=(",", ":")))
        .replace("{managed_deployments}", ", ".join(sorted(managed)))
        .replace("{min_replicas}", str(min_r))
        .replace("{max_replicas}", str(max_r))
    )


def _parse_strict_json(text: str) -> dict[str, Any]:
    text = text.strip()
    # Some models still wrap in ```json fences — strip them defensively.
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as e:
        raise PlannerError(f"non-JSON response: {e}")
    if not isinstance(parsed, dict):
        raise PlannerError("plan must be a JSON object")
    return parsed


async def _call_anthropic(prompt: str) -> dict[str, Any]:
    if not ANTHROPIC_API_KEY:
        raise PlannerError("anthropic api key missing")
    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body = {
        "model": ANTHROPIC_MODEL,
        "max_tokens": 600,
        "temperature": 0,
        "messages": [{"role": "user", "content": prompt}],
    }
    async with httpx.AsyncClient(timeout=LLM_TIMEOUT_SECONDS) as client:
        resp = await client.post(
            "https://api.anthropic.com/v1/messages", headers=headers, json=body
        )
    if resp.status_code >= 400:
        raise PlannerError(f"anthropic http {resp.status_code}: {resp.text[:200]}")
    payload = resp.json()
    content = payload.get("content") or []
    if not content:
        raise PlannerError("empty anthropic response")
    text = content[0].get("text", "")
    return _parse_strict_json(text)


async def _call_openai(prompt: str) -> dict[str, Any]:
    if not OPENAI_API_KEY:
        raise PlannerError("openai api key missing")
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": OPENAI_MODEL,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": "You are an SRE allocator. Return strict JSON only.",
            },
            {"role": "user", "content": prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=LLM_TIMEOUT_SECONDS) as client:
        resp = await client.post(
            f"{OPENAI_BASE_URL}/chat/completions", headers=headers, json=body
        )
    if resp.status_code >= 400:
        raise PlannerError(f"openai http {resp.status_code}: {resp.text[:200]}")
    payload = resp.json()
    choices = payload.get("choices") or []
    if not choices:
        raise PlannerError("empty openai response")
    text = choices[0].get("message", {}).get("content", "")
    return _parse_strict_json(text)


async def _call_local(_: str) -> dict[str, Any]:
    # Dev/CI provider: returns a quiet plan so the loop still exercises validation+execution.
    return {
        "reasoning": "local-stub: no-op",
        "degradation_level": 0,
        "scale": [],
        "cooldown_seconds": 15,
    }


PROVIDERS = {
    "anthropic": _call_anthropic,
    "openai": _call_openai,
    "local": _call_local,
}


async def plan(
    snapshot: dict[str, Any],
    managed: set[str],
    min_replicas: int,
    max_replicas: int,
) -> tuple[dict[str, Any], float]:
    """
    Returns (parsed_plan, latency_seconds). Raises PlannerError on any failure.
    """
    fn = PROVIDERS.get(PROVIDER)
    if fn is None:
        raise PlannerError(f"unknown provider: {PROVIDER}")
    prompt = render_prompt(snapshot, managed, min_replicas, max_replicas)
    t0 = time.monotonic()
    parsed = await fn(prompt)
    return parsed, time.monotonic() - t0


def provider_name() -> str:
    return PROVIDER
