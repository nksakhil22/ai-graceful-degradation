from __future__ import annotations

import asyncio
import logging
import os
import docker as docker_sdk
from docker.errors import APIError, NotFound
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from . import metrics as m
from .decision_log import DecisionLogger
from .observer import Observer
from .planner import PlannerError, plan as run_planner, provider_name
from .redis_client import AgentRedis
from .rules import RulesEngine
from .scaler import Scaler
from .validator import ValidationError, validate_plan

SERVICE_NAME = "ai-agent"
INTERVAL = int(os.getenv("AI_AGENT_SCALE_INTERVAL_SECONDS", "15"))
NAMESPACE = os.getenv("AI_AGENT_TARGET_NAMESPACE", "app")
MAX_REPLICAS = int(os.getenv("AI_AGENT_MAX_REPLICAS", "10"))
MIN_REPLICAS = int(os.getenv("AI_AGENT_MIN_REPLICAS", "1"))
SCALE_COOLDOWN = int(os.getenv("AI_AGENT_ACTION_COOLDOWN_SECONDS", "15"))
DEGRADE_COOLDOWN = int(os.getenv("AI_AGENT_DEGRADE_COOLDOWN_SECONDS", "15"))

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
log = logging.getLogger(SERVICE_NAME)

scaler: Scaler | None = None
redis_client: AgentRedis | None = None
observer: Observer | None = None
rules_engine: RulesEngine | None = None
decision_logger = DecisionLogger()

state: dict[str, Any] = {
    "iterations": 0,
    "k8s_available": False,
    "redis_connected": False,
    "last_plan": None,
    "last_plan_source": None,
    "last_snapshot": None,
    "last_db_log_id": None,
    "last_llm_latency_seconds": None,
    "last_degrade_at": 0.0,
    "consecutive_llm_failures": 0,
    "counters": {
        "ticks": 0,
        "plan_llm": 0,
        "plan_rules": 0,
        "plan_noop": 0,
        "validator_rejections": 0,
        "scale_actions": 0,
        "degrade_actions": 0,
        "llm_failures": 0,
    },
    "cooldowns": {},
    "last_validation_error": None,
    "prom_validation": None,
}


def _bump(counter: str, n: int = 1) -> None:
    state["counters"][counter] = state["counters"].get(counter, 0) + n


async def _execute_plan(validated: dict[str, Any]) -> dict[str, Any]:
    """
    Apply the validated plan: degradation level via Redis, scale actions via K8s.
    Records cooldowns on successful actions.
    """
    assert scaler is not None and redis_client is not None
    actions: list[dict[str, Any]] = []
    all_ok = True

    # ----- degradation level -----
    desired_level = int(validated.get("degradation_level", 0))
    current_level = await redis_client.get_degradation_level()
    now = time.time()
    degrade_cd_remaining = max(0.0, DEGRADE_COOLDOWN - (now - state["last_degrade_at"]))
    if desired_level != current_level:
        if degrade_cd_remaining > 0:
            actions.append(
                {
                    "type": "degrade",
                    "from": current_level,
                    "to": desired_level,
                    "applied": False,
                    "reason": f"cooldown {int(degrade_cd_remaining)}s",
                }
            )
            m.ACTIONS.labels(type="degrade", outcome="skipped").inc()
            all_ok = False
        else:
            changed = await redis_client.set_degradation_level(desired_level)
            actions.append(
                {
                    "type": "degrade",
                    "from": current_level,
                    "to": desired_level,
                    "applied": changed,
                }
            )
            if changed:
                state["last_degrade_at"] = now
                _bump("degrade_actions")
                m.ACTIONS.labels(type="degrade", outcome="applied").inc()
            else:
                m.ACTIONS.labels(type="degrade", outcome="failed").inc()
                all_ok = False

    # ----- scale actions -----
    for entry in validated.get("scale", []):
        deployment = entry["deployment"]
        replicas = entry["replicas"]
        result = await asyncio.to_thread(scaler.scale, deployment, replicas)
        actions.append({"type": "scale", **result})
        if result.get("scaled"):
            _bump("scale_actions")
            m.ACTIONS.labels(type="scale", outcome="applied").inc()
            await redis_client.record_action(deployment, validated.get("cooldown_seconds", SCALE_COOLDOWN))
        else:
            m.ACTIONS.labels(type="scale", outcome="failed").inc()
            all_ok = False

    outcome = "applied" if all_ok else "partial-failure"
    if not actions:
        outcome = "noop"
    return {"executed": True, "outcome": outcome, "actions": actions}


async def _plan_for_tick(snapshot: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """
    Returns (validated_plan, source). Implements the two-strikes LLM rule:
      - on the 1st consecutive LLM failure, emit a noop plan (skip the tick).
      - on the 2nd+ consecutive failure, run the rules engine.
    """
    assert scaler is not None and redis_client is not None and rules_engine is not None

    cooldowns = await redis_client.cooldowns_snapshot(sorted(scaler.managed))
    try:
        raw_plan, latency = await run_planner(
            snapshot, scaler.managed, MIN_REPLICAS, MAX_REPLICAS
        )
        state["last_llm_latency_seconds"] = round(latency, 3)
        m.LLM_LATENCY.observe(latency)
    except PlannerError as e:
        state["consecutive_llm_failures"] += 1
        _bump("llm_failures")
        m.LLM_FAILURES.inc()
        log.warning(
            "planner failed (%d consecutive): %s", state["consecutive_llm_failures"], e
        )
        if state["consecutive_llm_failures"] < 2:
            noop = {
                "degradation_level": int(snapshot.get("degradation_level") or 0),
                "scale": [],
                "reasoning": f"llm-failed-once:{e}",
                "cooldown_seconds": 15,
            }
            return validate_plan(noop, scaler.managed, MIN_REPLICAS, MAX_REPLICAS, cooldowns), "noop"
        fallback = rules_engine.plan(snapshot, reason=str(e))
        try:
            return (
                validate_plan(fallback, scaler.managed, MIN_REPLICAS, MAX_REPLICAS, cooldowns),
                "rules",
            )
        except ValidationError as ve:
            log.error("rules plan failed validation: %s", ve)
            _bump("validator_rejections")
            m.VALIDATOR_REJECTIONS.inc()
            state["last_validation_error"] = str(ve)
            noop = {"degradation_level": int(snapshot.get("degradation_level") or 0),
                    "scale": [], "reasoning": f"rules-invalid:{ve}", "cooldown_seconds": 15}
            return validate_plan(noop, scaler.managed, MIN_REPLICAS, MAX_REPLICAS, cooldowns), "noop"

    # LLM produced something; try to validate.
    try:
        validated = validate_plan(
            raw_plan, scaler.managed, MIN_REPLICAS, MAX_REPLICAS, cooldowns
        )
        state["consecutive_llm_failures"] = 0
        return validated, "llm"
    except ValidationError as ve:
        state["consecutive_llm_failures"] += 1
        _bump("validator_rejections")
        m.VALIDATOR_REJECTIONS.inc()
        state["last_validation_error"] = str(ve)
        log.warning(
            "validator rejected plan (%d consecutive failures): %s",
            state["consecutive_llm_failures"],
            ve,
        )
        if state["consecutive_llm_failures"] < 2:
            noop = {
                "degradation_level": int(snapshot.get("degradation_level") or 0),
                "scale": [],
                "reasoning": f"validator-rejected:{ve}",
                "cooldown_seconds": 15,
            }
            return (
                validate_plan(noop, scaler.managed, MIN_REPLICAS, MAX_REPLICAS, cooldowns),
                "noop",
            )
        fallback = rules_engine.plan(snapshot, reason=f"validator-rejected:{ve}")
        return (
            validate_plan(fallback, scaler.managed, MIN_REPLICAS, MAX_REPLICAS, cooldowns),
            "rules",
        )


async def control_loop() -> None:
    assert scaler is not None and redis_client is not None and observer is not None
    while True:
        try:
            _bump("ticks")
            m.TICKS.inc()
            try:
                state["prom_validation"] = await asyncio.to_thread(
                    scaler.prom.validate_standard_queries
                )
            except Exception:
                state["prom_validation"] = None
            snapshot = await observer.build_async()
            validated, source = await _plan_for_tick(snapshot)
            _bump({"llm": "plan_llm", "rules": "plan_rules", "noop": "plan_noop"}[source])
            m.PLAN_VALID.labels(source=source).inc()
            execution = await _execute_plan(validated)

            decision_id = await asyncio.to_thread(
                decision_logger.log_decision,
                snapshot,
                validated,
                validated.get("degradation_level"),
                execution["executed"],
                execution["outcome"],
            )

            state["iterations"] += 1
            state["last_snapshot"] = snapshot
            state["last_plan"] = validated
            state["last_plan_source"] = source
            state["last_db_log_id"] = decision_id
            state["cooldowns"] = await redis_client.cooldowns_snapshot(sorted(scaler.managed))
            log.info(
                "tick=%d source=%s level=%s actions=%d outcome=%s",
                state["iterations"],
                source,
                validated.get("degradation_level"),
                len(execution["actions"]),
                execution["outcome"],
            )
        except Exception as e:
            log.exception("control loop error: %s", e)
        await asyncio.sleep(INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global scaler, redis_client, observer, rules_engine
    scaler = Scaler(namespace=NAMESPACE)
    redis_client = AgentRedis()
    await redis_client.connect()
    rules_engine = RulesEngine(min_replicas=MIN_REPLICAS, max_replicas=MAX_REPLICAS)
    # Observer needs a sync getter for the current degradation level; we keep a
    # background task refreshing a small cache so the snapshot builder never blocks.
    # Seed the cache explicitly via one best-effort fetch so the first control-loop
    # tick observes the real Redis value instead of the default 0 (G2 race fix).
    state["_observed_level"] = 0
    try:
        state["_observed_level"] = await redis_client.get_degradation_level()
    except Exception:
        # Leave it at 0; the refresher task below will correct it on its next pass.
        pass

    async def refresh_level_cache():
        while True:
            try:
                state["_observed_level"] = await redis_client.get_degradation_level()
            except Exception:
                state["_observed_level"] = 0
            await asyncio.sleep(2)

    async def refresh_queue_metrics():
        # Fast sampler for kafka_lag + outbox. The control loop only rebuilds
        # the whole snapshot every AI_AGENT_SCALE_INTERVAL_SECONDS (15s by
        # default) which leaves these two values stale on the dashboard.
        # This task overlays fresh values onto state["last_snapshot"] every
        # 2s without firing planning decisions.
        while True:
            try:
                snap = state.get("last_snapshot")
                if snap is not None:
                    # kafka consumer lag per topic
                    orders_lag = scaler.prom.query(
                        'sum(kafka_consumer_lag{topic="orders"})'
                    ).value
                    payments_lag = scaler.prom.query(
                        'sum(kafka_consumer_lag{topic="payments"})'
                    ).value
                    snap["kafka_lag"] = {
                        "orders": int(orders_lag) if orders_lag is not None else None,
                        "payments": int(payments_lag) if payments_lag is not None else None,
                    }
                    # outbox sizes from redis
                    snap["outbox"] = await redis_client.queue_sizes()
            except Exception:
                # Best-effort; leave previous values in place on transient errors.
                pass
            await asyncio.sleep(2)

    observer = Observer(
        prom=scaler.prom,
        # Pass `observed` (managed + platform deployments) so per-service
        # CPU/mem/p95 also flow for api-gateway / ai-agent. The validator
        # still gates writes on `scaler.managed`.
        managed=scaler.observed,
        get_deployment_state=scaler.observe,
        get_degradation_level=lambda: state.get("_observed_level", 0),
        get_queue_sizes=redis_client.queue_sizes,
    )

    state["k8s_available"] = scaler.available
    state["redis_connected"] = redis_client.connected

    level_task = asyncio.create_task(refresh_level_cache())
    queue_task = asyncio.create_task(refresh_queue_metrics())
    loop_task = asyncio.create_task(control_loop())
    try:
        yield
    finally:
        loop_task.cancel()
        level_task.cancel()
        queue_task.cancel()
        await redis_client.close()


app = FastAPI(title=SERVICE_NAME, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health/live")
def live():
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready")
def ready():
    return {
        "status": "ready",
        "service": SERVICE_NAME,
        "k8s": state["k8s_available"],
        "redis": state["redis_connected"],
    }


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "namespace": NAMESPACE, "provider": provider_name()}


@app.get("/decisions")
def decisions(limit: int = Query(20, ge=1, le=200)):
    rows = decision_logger.list_decisions(limit=limit)
    return {"count": len(rows), "decisions": rows}


@app.get("/metrics")
def metrics_endpoint():
    body, content_type = m.render()
    return Response(content=body, media_type=content_type)


# Known compose service / container names used by the docker fallback below.
# The docker socket must be mounted into the ai-agent container for this to
# work: `-v /var/run/docker.sock:/var/run/docker.sock`.
COMPOSE_SERVICES = {
    "user-service",
    "product-service",
    "order-service",
    "payment-service",
    "kafka",
    "postgres",
    "redis",
    "api-gateway",
}


def _docker_compose_action(action: str, container: str) -> None:
    # Uses the Docker SDK against the mounted host socket. Synchronous; the
    # caller wraps in asyncio.to_thread.
    client = docker_sdk.from_env()
    try:
        c = client.containers.get(container)
        if action == "stop":
            c.stop(timeout=5)
        elif action == "start":
            c.start()
        else:
            raise ValueError(f"unknown action: {action}")
    finally:
        client.close()


@app.post("/sim/scale/{deployment}")
async def sim_scale(deployment: str, replicas: int = Query(..., ge=0, le=10)):
    """
    Failure-injection endpoint used by the dashboard's simulator.
    Scales a managed deployment directly (bypasses cooldown). In K8s mode
    this patches the Deployment's replica count; in compose mode it falls
    back to stopping/starting the matching container via the Docker SDK so
    the gateway's circuit breaker still trips.
    """
    if scaler is None or not scaler.available:
        # Compose-mode fallback: talk to the host Docker daemon.
        if deployment not in COMPOSE_SERVICES:
            raise HTTPException(status_code=503, detail="k8s client unavailable")
        action = "stop" if replicas == 0 else "start"
        try:
            await asyncio.to_thread(_docker_compose_action, action, deployment)
        except NotFound:
            raise HTTPException(
                status_code=404,
                detail=f"container {deployment} not found",
            )
        except APIError as e:
            raise HTTPException(status_code=503, detail=f"docker {action} failed: {e.explanation or e}")
        return {
            "scaled": True,
            "mode": "compose",
            "deployment": deployment,
            "replicas": replicas,
            "action": f"docker {action}",
        }
    # K8s mode. The agent's *planner* is restricted to scaler.managed for
    # safety, but the failure-simulator endpoint deliberately accepts a wider
    # set so demos can kill infra (kafka, postgres, redis) too. The patch
    # below uses the raw K8s API; replicas=0 is allowed (the validator's
    # min-replicas guard intentionally doesn't apply to simulation).
    SIM_ALLOWED_INFRA = {"kafka", "postgres", "redis"}
    allowed = scaler.managed | SIM_ALLOWED_INFRA
    if deployment not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"deployment '{deployment}' not in simulator allowlist: {sorted(allowed)}",
        )
    body = {"spec": {"replicas": int(replicas)}}
    try:
        await asyncio.to_thread(
            scaler.apps.patch_namespaced_deployment_scale,
            deployment,
            scaler.namespace,
            body,
        )
        return {"scaled": True, "deployment": deployment, "replicas": replicas}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/status")
def status():
    return {
        "service": SERVICE_NAME,
        "provider": provider_name(),
        "k8s_available": state["k8s_available"],
        "redis_connected": state["redis_connected"],
        "iterations": state["iterations"],
        "counters": state["counters"],
        "consecutive_llm_failures": state["consecutive_llm_failures"],
        "last_llm_latency_seconds": state["last_llm_latency_seconds"],
        "last_plan_source": state["last_plan_source"],
        "last_plan": state["last_plan"],
        "last_snapshot": state["last_snapshot"],
        "last_validation_error": state["last_validation_error"],
        "cooldowns": state["cooldowns"],
        "last_db_log_id": state["last_db_log_id"],
        "prometheus_query_validation": state.get("prom_validation"),
    }
