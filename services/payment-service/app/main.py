import os
import random
import time
from contextlib import suppress
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from prometheus_client import Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST
from psycopg.errors import Error as PsycopgError

from app.consumer import PaymentConsumer
from app.db import DatabaseClient
from app.telemetry import setup_otel

SERVICE_NAME = "payment-service"
app = FastAPI(title=SERVICE_NAME)
setup_otel(app)

REQS = Counter("payment_service_requests_total", "reqs", ["endpoint", "status"])
LAT = Histogram("payment_service_request_seconds", "latency", ["endpoint"])
AUTH_TOTAL = Counter(
    "payment_authorizations_total", "payment outcomes", ["status"]
)
CONSUMER_LAG = Gauge("kafka_consumer_lag", "consumer lag", ["topic"])
@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

db_client = DatabaseClient()
consumer = PaymentConsumer(db_client, AUTH_TOTAL, CONSUMER_LAG)
consumer_task = None
lag_sampler_task = None


class ManualPaymentRequest(BaseModel):
    # Manual trigger exists for test convenience while Kafka remains primary path.
    order_id: str
    amount: float = 10.0


@app.middleware("http")
async def request_observability(request: Request, call_next):
    # Shared middleware ensures every endpoint emits consistent logs/metrics.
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
    # Startup creates DB/Kafka resources and launches background order consumer
    # plus a periodic lag sampler so the dashboard reflects real lag even when
    # the consumer is idle.
    global consumer_task, lag_sampler_task
    await db_client.connect()
    await consumer.start()
    consumer_task = consumer.create_background_task()
    lag_sampler_task = consumer.create_lag_sampler_task(interval_seconds=2.0)


@app.on_event("shutdown")
async def shutdown():
    # Shutdown cancels background loops first, then closes external dependencies.
    global consumer_task, lag_sampler_task
    for t in (consumer_task, lag_sampler_task):
        if t:
            t.cancel()
            with suppress(Exception):
                await t
    await consumer.stop()
    await db_client.close()


@app.get("/health/live")
async def live():
    # Liveness stays independent from dependencies for stable restart behavior.
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready")
async def ready():
    # Readiness requires healthy Postgres and Kafka client state.
    try:
        await db_client.ping()
    except PsycopgError:
        return JSONResponse(status_code=503, content={"reason": "postgres unreachable"})
    if not consumer.is_kafka_ready:
        return JSONResponse(status_code=503, content={"reason": "kafka unreachable"})
    return {"status": "ready", "service": SERVICE_NAME}


@app.get("/")
async def root():
    # Root endpoint helps operators verify active environment quickly.
    return {"service": SERVICE_NAME, "env": os.getenv("ENVIRONMENT", "local")}


@app.get("/payments/{payment_id}")
async def get_payment(payment_id: str):
    # Read endpoint exposes persisted payment state for API tests and UI polling.
    try:
        payment = await db_client.get_payment(payment_id)
    except PsycopgError:
        return JSONResponse(status_code=503, content={"error": "upstream unavailable"})
    if not payment:
        return JSONResponse(status_code=404, content={"error": "not found"})
    return payment


@app.post("/payments")
async def create_payment(payload: ManualPaymentRequest):
    # Manual write simulates authorization for local testing without Kafka input.
    status = "authorized" if random.random() > 0.2 else "declined"
    payment_id = f"pay:{payload.order_id}"
    try:
        await db_client.create_payment(payment_id, payload.order_id, status)
    except PsycopgError:
        return JSONResponse(status_code=503, content={"error": "upstream unavailable"})
    AUTH_TOTAL.labels(status=status).inc()
    return {"id": payment_id, "order_id": payload.order_id, "status": status}
