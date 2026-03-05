import os
import time
import uuid
from contextlib import suppress
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from psycopg.errors import Error as PsycopgError
from redis.exceptions import RedisError

from app.cache import CacheClient
from app.db import DatabaseClient
from app.producer import OrderProducer
from app.telemetry import setup_otel

SERVICE_NAME = "order-service"
app = FastAPI(title=SERVICE_NAME)
setup_otel(app)

REQS = Counter("order_service_requests_total", "reqs", ["endpoint", "status"])
LAT = Histogram("order_service_request_seconds", "latency", ["endpoint"])
@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

db_client = DatabaseClient()
cache_client = CacheClient()
producer = OrderProducer()
outbox_task = None


class OrderItem(BaseModel):
    # Each item models a product purchase unit used by producer payloads.
    product_id: str
    qty: int


class CreateOrderRequest(BaseModel):
    # Request validation enforces stable input for gateway/frontend clients.
    user_id: str
    items: List[OrderItem]


@app.middleware("http")
async def request_observability(request: Request, call_next):
    # Shared middleware emits structured logs and Prometheus metrics uniformly.
    start = time.perf_counter()
    endpoint = request.url.path
    status_code = 500
    trace_id = request.headers.get("x-trace-id")
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        latency_s = time.perf_counter() - start
        REQS.labels(endpoint=endpoint, status=str(status_code)).inc()
        LAT.labels(endpoint=endpoint).observe(latency_s)
        line = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "service": SERVICE_NAME,
            "endpoint": endpoint,
            "status": status_code,
            "latency_ms": round(latency_s * 1000, 2),
        }
        if trace_id:
            line["trace_id"] = trace_id
        print(line, flush=True)


@app.on_event("startup")
async def startup():
    # Startup eagerly initializes dependencies. Kafka may be down at boot —
    # log and continue; send_order() will retry the connection per request
    # and fall to the Redis outbox if Kafka still isn't reachable.
    global outbox_task
    await db_client.connect()
    await cache_client.connect()
    try:
        await producer.start()
    except Exception as e:
        print({"service": SERVICE_NAME, "msg": "producer.start failed at boot, will lazy-retry", "err": str(e)}, flush=True)
    outbox_task = producer.create_outbox_drain_task(cache_client)


@app.on_event("shutdown")
async def shutdown():
    # Graceful shutdown stops background draining and closes dependency clients.
    global outbox_task
    if outbox_task:
        outbox_task.cancel()
        with suppress(Exception):
            await outbox_task
    await producer.stop()
    await cache_client.close()
    await db_client.close()


@app.get("/health/live")
async def live():
    # Liveness confirms process health only and intentionally ignores deps.
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready")
async def ready():
    # Kafka is intentionally NOT a readiness dependency: the service is
    # designed to spill failed publishes into the Redis outbox during a
    # Kafka outage, so we must stay in the gateway's rotation when Kafka
    # is down. Otherwise k8s pulls us out, the gateway's fallback runs
    # instead, and `orders:outbox` never grows.
    try:
        await db_client.ping()
    except PsycopgError:
        return JSONResponse(status_code=503, content={"reason": "postgres unreachable"})
    return {"status": "ready", "service": SERVICE_NAME, "kafka_optional": True}


@app.get("/")
async def root():
    # Root endpoint supports quick smoke-checks in local and compose deployments.
    return {"service": SERVICE_NAME, "env": os.getenv("ENVIRONMENT", "local")}


@app.post("/orders")
async def create_order(payload: CreateOrderRequest):
    # The write flow follows degradation-aware behavior: prefer DB+Kafka, degrade
    # to outbox when Kafka is down, and allow Redis-only emergency acceptance.
    order_id = str(uuid.uuid4())
    level = await cache_client.get_degradation_level_safe()
    order_event = {
        "id": order_id,
        "user_id": payload.user_id,
        "items": [item.model_dump() for item in payload.items],
        "ts": datetime.now(timezone.utc).isoformat(),
    }

    if level >= 3:
        await cache_client.push_emergency_order(order_event)
        return JSONResponse(
            content={"id": order_id, "status": "queued"},
            headers={"x-degraded": "postgres-down"},
        )

    try:
        await db_client.create_order(order_id, payload.user_id, "queued")
    except PsycopgError:
        return JSONResponse(status_code=503, content={"error": "upstream unavailable"})

    if level >= 2:
        await cache_client.push_outbox(order_event)
        return JSONResponse(
            content={"id": order_id, "status": "queued"},
            headers={"x-degraded": "kafka-down"},
        )

    try:
        await producer.send_order(order_event)
    except Exception:
        await cache_client.push_outbox(order_event)
        return JSONResponse(
            content={"id": order_id, "status": "queued"},
            headers={"x-degraded": "kafka-down"},
        )
    return {"id": order_id, "status": "queued"}


@app.get("/orders/{order_id}")
async def get_order(order_id: str):
    # Reads return stable API shape for order polling by downstream consumers.
    try:
        order = await db_client.get_order(order_id)
    except PsycopgError:
        return JSONResponse(status_code=503, content={"error": "upstream unavailable"})
    if not order:
        return JSONResponse(status_code=404, content={"error": "not found"})
    return order
