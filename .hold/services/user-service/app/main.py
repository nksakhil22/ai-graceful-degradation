import os
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from psycopg.errors import Error as PsycopgError
from redis.exceptions import RedisError

from app.cache import CacheClient
from app.db import DatabaseClient
from app.telemetry import setup_otel

SERVICE_NAME = "user-service"
app = FastAPI(title=SERVICE_NAME)
setup_otel(app)

REQS = Counter("user_service_requests_total", "reqs", ["endpoint", "status"])
LAT = Histogram("user_service_request_seconds", "latency", ["endpoint"])
@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    # Direct route (no mount) avoids the 307 redirect Prometheus would otherwise
    # follow on every scrape — keeps the access log clean.
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

db_client = DatabaseClient()
cache_client = CacheClient()


class CreateUserRequest(BaseModel):
    # This schema enforces input shape so writes remain predictable for clients.
    name: str


@app.middleware("http")
async def request_observability(request: Request, call_next):
    # This middleware centralizes metrics + structured logs so every request is
    # observed consistently without duplicating code in each endpoint.
    start = time.perf_counter()
    endpoint = request.url.path
    trace_id = request.headers.get("x-trace-id")
    status_code = 500
    response: Optional[Response] = None
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        latency_seconds = time.perf_counter() - start
        REQS.labels(endpoint=endpoint, status=str(status_code)).inc()
        LAT.labels(endpoint=endpoint).observe(latency_seconds)
        log_line = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "service": SERVICE_NAME,
            "endpoint": endpoint,
            "status": status_code,
            "latency_ms": round(latency_seconds * 1000, 2),
        }
        if trace_id:
            log_line["trace_id"] = trace_id
        print(log_line, flush=True)


@app.on_event("startup")
async def startup():
    # Opening external clients at startup avoids reconnect work per request and
    # lets readiness checks reflect real dependency state.
    await db_client.connect()
    await cache_client.connect()


@app.on_event("shutdown")
async def shutdown():
    # Graceful teardown prevents dangling sockets during container restarts.
    await db_client.close()
    await cache_client.close()


@app.get("/health/live")
async def live():
    # Liveness must only show process health, so it never touches dependencies.
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready")
async def ready():
    # Readiness protects traffic routing by confirming both Postgres and Redis
    # are reachable before declaring this instance ready.
    try:
        await db_client.ping()
    except PsycopgError:
        return JSONResponse(
            status_code=503, content={"reason": "postgres unreachable"}
        )
    try:
        await cache_client.ping()
    except RedisError:
        return JSONResponse(status_code=503, content={"reason": "redis unreachable"})
    return {"status": "ready", "service": SERVICE_NAME}


@app.get("/")
async def root():
    # Root remains a simple identity endpoint for smoke checks in local/dev envs.
    return {"service": SERVICE_NAME, "env": os.getenv("ENVIRONMENT", "local")}


@app.get("/users/{user_id}")
async def get_user(user_id: str):
    # Read flow prioritizes cache for low-latency reads, then DB on misses, with
    # write-back to cache so subsequent requests avoid DB load.
    try:
        cached_user = await cache_client.get_user(user_id)
    except RedisError:
        cached_user = None
    if cached_user:
        return cached_user

    try:
        user = await db_client.get_user(user_id)
    except PsycopgError:
        # During DB outages, we degrade gracefully and still serve cached data
        # when available, communicating degraded mode via response header.
        try:
            fallback_user = await cache_client.get_user(user_id)
        except RedisError:
            fallback_user = None
        if fallback_user:
            return JSONResponse(
                content=fallback_user, headers={"x-degraded": "cache"}
            )
        return JSONResponse(status_code=503, content={"error": "upstream unavailable"})

    if not user:
        raise HTTPException(status_code=404, detail="user not found")

    try:
        await cache_client.set_user(user_id, user)
    except RedisError:
        # Cache write failure should not break successful DB reads.
        pass
    return user


@app.post("/users/{user_id}")
async def create_user(user_id: str, payload: CreateUserRequest):
    # Write path checks system degradation level from Redis and skips DB writes
    # when gateway signals severe degradation, protecting upstream resources.
    try:
        degradation_level = await cache_client.get_degradation_level()
    except RedisError:
        degradation_level = 0
    if degradation_level >= 2:
        return JSONResponse(
            status_code=503, content={"error": "writes disabled by degradation level"}
        )

    try:
        user = await db_client.create_user(user_id, payload.name)
    except PsycopgError:
        return JSONResponse(status_code=503, content={"error": "upstream unavailable"})

    try:
        await cache_client.set_user(user_id, user)
    except RedisError:
        # Cache write errors are tolerated because DB is the source of truth.
        pass
    return user
