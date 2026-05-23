import os
import time
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from psycopg.errors import Error as PsycopgError
from redis.exceptions import RedisError

from app.cache import CacheClient
from app.db import DatabaseClient
from app.telemetry import setup_otel

SERVICE_NAME = "product-service"
app = FastAPI(title=SERVICE_NAME)
setup_otel(app)

REQS = Counter("product_service_requests_total", "reqs", ["endpoint", "status"])
LAT = Histogram("product_service_request_seconds", "latency", ["endpoint"])
@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

db_client = DatabaseClient()
cache_client = CacheClient()
STATIC_PRODUCTS = [
    {"id": "fallback-1", "name": "Basic Widget", "price": 9.99},
    {"id": "fallback-2", "name": "Emergency Gadget", "price": 14.99},
]


@app.middleware("http")
async def request_observability(request: Request, call_next):
    # Shared middleware emits uniform request logs and Prometheus metrics.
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
    # Startup initializes clients and best-effort warms cached full catalog.
    await db_client.connect()
    await cache_client.connect()
    try:
        products = await db_client.list_products()
        if products:
            await cache_client.set_products(products)
            for product in products:
                await cache_client.set_product(product["id"], product)
    except Exception:
        pass


@app.on_event("shutdown")
async def shutdown():
    # Graceful shutdown closes dependency clients to free resources.
    await cache_client.close()
    await db_client.close()


@app.get("/health/live")
async def live():
    # Liveness validates process state only, independent of backing services.
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready")
async def ready():
    # Readiness checks both Postgres and Redis so traffic only hits healthy pods.
    try:
        await db_client.ping()
    except PsycopgError:
        return JSONResponse(status_code=503, content={"reason": "postgres unreachable"})
    try:
        await cache_client.ping()
    except RedisError:
        return JSONResponse(status_code=503, content={"reason": "redis unreachable"})
    return {"status": "ready", "service": SERVICE_NAME}


@app.get("/")
async def root():
    # Root endpoint is kept for simple environment verification checks.
    return {"service": SERVICE_NAME, "env": os.getenv("ENVIRONMENT", "local")}


@app.get("/products")
async def list_products(q: str | None = None):
    # Catalog reads prefer DB, fall back to Redis cache, then static emergency data.
    try:
        products = await db_client.list_products(q=q)
        await cache_client.set_products(products)
        for product in products:
            await cache_client.set_product(product["id"], product)
        return products
    except PsycopgError:
        try:
            cached = await cache_client.get_products()
            if cached:
                return JSONResponse(content=cached, headers={"x-degraded": "cache"})
        except RedisError:
            pass
        return JSONResponse(content=_filter_static(q), headers={"x-degraded": "static"})


@app.get("/products/{product_id}")
async def get_product(product_id: str):
    # Single-product read mirrors list fallback chain to keep UI resilient.
    try:
        product = await db_client.get_product(product_id)
        if not product:
            return JSONResponse(status_code=404, content={"error": "not found"})
        await cache_client.set_product(product_id, product)
        return product
    except PsycopgError:
        try:
            cached = await cache_client.get_product(product_id)
            if cached:
                return JSONResponse(content=cached, headers={"x-degraded": "cache"})
        except RedisError:
            pass
        for static_product in STATIC_PRODUCTS:
            if static_product["id"] == product_id:
                return JSONResponse(
                    content=static_product, headers={"x-degraded": "static"}
                )
        return JSONResponse(status_code=404, content={"error": "not found"})


def _filter_static(q: str | None):
    # Local helper keeps fallback list endpoint-compatible and supports stretch q.
    if not q:
        return STATIC_PRODUCTS
    q_lower = q.lower()
    return [p for p in STATIC_PRODUCTS if q_lower in p["name"].lower()]
