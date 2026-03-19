"""
API Gateway - The central resilience point.
Implements circuit breakers, shared degradation state, and fallback routing.

How it works: Proxies requests to backend services using httpx, wrapped in pybreaker 
circuit breakers. If a service fails consistently, the breaker opens and returns 
a graceful fallback response.
"""
import os
import json
import time
from typing import Dict, Any
import httpx
from fastapi import FastAPI, HTTPException, Request, Response as FastAPIResponse
from fastapi.middleware.cors import CORSMiddleware
import asyncio
import time as _time

from tenacity import retry, stop_after_attempt, retry_if_exception_type, RetryError


# ---------------------------------------------------------------------------
# Async-native circuit breaker.
#
# We previously used pybreaker, but pybreaker's `.call_async()` is implemented
# in terms of Tornado's `gen.coroutine` (it references an undefined `gen` at
# module scope when Tornado isn't installed). And pybreaker's `.call()` only
# tracks the synchronous part of the call — when given an async function it
# sees the returned coroutine as a successful return value and never observes
# the actual upstream failure during `await`, so the breaker never opened.
#
# The implementation below is a minimal asyncio-native breaker that preserves
# the small subset of pybreaker's public surface this gateway depends on
# (`current_state`, `fail_counter`) so the rest of the code didn't have to
# change.
# ---------------------------------------------------------------------------


class CircuitBreakerError(Exception):
    """Raised when the breaker is open and the call is short-circuited."""


class CircuitBreaker:
    def __init__(self, fail_max: int, reset_timeout: float):
        self.fail_max = fail_max
        self.reset_timeout = reset_timeout
        self.fail_counter = 0
        self._state = "closed"  # closed | half_open | open
        self._opened_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def current_state(self) -> str:
        # Surface a half-open hint to anyone reading `current_state`, without
        # blocking on the lock — the actual transition still happens inside
        # `call_async`. The dashboard's gauge polls /status frequently so this
        # is enough for the UI to reflect what the next call will see.
        if self._state == "open" and (_time.monotonic() - self._opened_at) >= self.reset_timeout:
            return "half_open"
        return self._state

    async def call_async(self, func, *args, **kwargs):
        async with self._lock:
            if self._state == "open":
                if (_time.monotonic() - self._opened_at) >= self.reset_timeout:
                    self._state = "half_open"
                else:
                    raise CircuitBreakerError(f"breaker open ({self.fail_counter} failures)")
        try:
            result = await func(*args, **kwargs)
        except Exception:
            async with self._lock:
                self.fail_counter += 1
                if self._state == "half_open" or self.fail_counter >= self.fail_max:
                    self._state = "open"
                    self._opened_at = _time.monotonic()
            raise
        async with self._lock:
            # Successful probe in half-open closes the breaker; any success in
            # closed state resets the failure counter.
            self.fail_counter = 0
            self._state = "closed"
        return result
import redis.asyncio as redis
from prometheus_client import Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST
from app.fallbacks import fallback_users, fallback_products, fallback_orders, fallback_payments
from app.telemetry import setup_otel

SERVICE_NAME = "api-gateway"

# Routes to upstream services
ROUTES = {
    "users": os.getenv("USER_SERVICE_URL", "http://user-service:8000"),
    "products": os.getenv("PRODUCT_SERVICE_URL", "http://product-service:8000"),
    "orders": os.getenv("ORDER_SERVICE_URL", "http://order-service:8000"),
    "payments": os.getenv("PAYMENT_SERVICE_URL", "http://payment-service:8000"),
}

# Circuit breakers per service
breakers = {
  "users":    CircuitBreaker(fail_max=5, reset_timeout=30),
  "products": CircuitBreaker(fail_max=5, reset_timeout=30),
  "orders":   CircuitBreaker(fail_max=3, reset_timeout=60),
  "payments": CircuitBreaker(fail_max=3, reset_timeout=60),
}

# Redis client for degradation level and caching
redis_client = redis.Redis(host='redis', port=6379, decode_responses=True)

# Degradation level key
DEGRADATION_KEY = "system:degradation_level"
PUBSUB_CHANNEL = "degradation_changes"

# Prometheus metrics
gateway_requests_total = Counter(
    'gateway_requests_total',
    'Total requests processed by gateway',
    ['route', 'status', 'fallback']
)
gateway_upstream_latency_seconds = Histogram(
    'gateway_upstream_latency_seconds',
    'Latency of upstream requests',
    ['route']
)
gateway_breaker_state = Gauge(
    'gateway_breaker_state',
    'State of circuit breakers (0=closed, 1=half_open, 2=open)',
    ['route']
)
gateway_degradation_level = Gauge(
    'gateway_degradation_level',
    'Current degradation level'
)

app = FastAPI(title=SERVICE_NAME)
setup_otel(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# HTTP client with timeouts
client = httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=2.0))

async def update_degradation_level():
    """
    Updates the degradation level based on the number of open circuit breakers.
    This function counts open breakers and sets the level in Redis (0-3).
    It publishes changes via Redis Pub/Sub for real-time updates.
    Implemented to provide a system-wide degradation state that services can react to.
    """
    # The gateway sets a *floor* for the degradation level based on how many
    # breakers are open. The AI agent (see services/ai-agent) is allowed to set
    # a higher level for reasons the gateway can't observe (kafka lag, CPU,
    # forecasted load). We must not clobber its writes, so we publish
    # max(derived, stored). Lowering happens naturally as breakers close: when
    # the agent later writes a smaller value AND no breakers are open, the
    # max() collapses to that value.
    open_count = sum(1 for b in breakers.values() if str(b.current_state) == 'open')
    derived = min(open_count, 3)
    try:
        stored = int(await redis_client.get(DEGRADATION_KEY) or 0)
        published = max(derived, stored)
        if published != stored:
            await redis_client.set(DEGRADATION_KEY, published)
            await redis_client.publish(PUBSUB_CHANNEL, str(published))
        level = published
    except Exception:
        # If Redis down, can't update — fall back to the derived value locally.
        level = derived
    gateway_degradation_level.set(level)
    return level

def update_breaker_metrics():
    """
    Updates Prometheus metrics for breaker states.
    How: Maps pybreaker internal states to numeric values.
    Why: Required by Prometheus/Grafana to visualize system health.
    """
    state_map = {'closed': 0, 'half_open': 1, 'open': 2}
    for route, breaker in breakers.items():
        gateway_breaker_state.labels(route=route).set(state_map.get(str(breaker.current_state), 0))

@retry(stop=stop_after_attempt(2), retry=retry_if_exception_type((httpx.ConnectError, httpx.ConnectTimeout)))
async def call_upstream(method: str, url: str, **kwargs) -> httpx.Response:
    """
    Calls the upstream service with retry on connect errors.
    How: Uses tenacity to retry 1 time on connection failures.
    Why: Transient network blips shouldn't trip breakers, but 5xx errors should.
    """
    return await client.request(method, url, **kwargs)

@app.get("/health/live")
def live():
    """
    Liveness probe.
    Why: Allows K8s/Compose to know the process is running.
    """
    return {"status": "alive", "service": SERVICE_NAME}

@app.get("/health/ready")
async def ready():
    """
    Readiness probe.
    How: Pings Redis.
    Why: The gateway depends on Redis for the shared degradation level.
    """
    try:
        await redis_client.ping()
        return {"status": "ready"}
    except Exception:
        raise HTTPException(status_code=503, detail="Redis unreachable")

@app.get("/metrics")
async def metrics():
    """
    Prometheus metrics scraping endpoint.
    How: Updates gauges before returning the registry state.
    """
    update_breaker_metrics()
    await update_degradation_level()
    return FastAPIResponse(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.get("/status")
async def status():
    """
    Dashboard status endpoint.
    How: Aggregates breaker states and the global degradation level.
    Why: Consumed by the React frontend for real-time visualization.
    """
    breakers_status = {}
    fallbacks_active = []
    
    update_breaker_metrics()
    await update_degradation_level()

    for route, breaker in breakers.items():
        state = str(breaker.current_state)
        failures = breaker.fail_counter
        breakers_status[route] = {"state": state, "failures": failures}
        if state == "open":
            fallbacks_active.append(route)
    try:
        level_str = await redis_client.get(DEGRADATION_KEY)
        degradation_level = int(level_str) if level_str else 0
    except Exception:
        degradation_level = 0  # Default if Redis down
    return {
        "degradation_level": degradation_level,
        "breakers": breakers_status,
        "fallbacks_active": fallbacks_active
    }

@app.api_route("/{prefix}/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy(prefix: str, path: str, request: Request):
    """
    The core proxy logic.
    How: Maps paths like /users/1 to upstream URLs. Wraps calls in a circuit 
    breaker and returns predefined fallbacks on failure.
    Why: Isolates failures and prevents cascading crashes.
    """
    if prefix not in ROUTES:
        raise HTTPException(status_code=404, detail=f"unknown route '{prefix}'")
    
    # How: Normalizes paths by stripping leading/trailing slashes.
    # Why: Prevents 500 errors caused by double-slashes (e.g., /products//) 
    # which many upstream servers reject.
    base_upstream = f"{ROUTES[prefix].rstrip('/')}/{prefix}"
    clean_path = path.lstrip('/')
    upstream_url = f"{base_upstream}/{clean_path}" if clean_path else base_upstream
    
    body = await request.body()
    request_data = None
    if body:
        try:
            request_data = json.loads(body)
        except Exception:
            pass
    
    start_time = time.time()
    fallback_used = "false"
    
    try:
        # Use our inline async breaker (see top of file) so failures during
        # `await` actually count toward the failure counter and the breaker
        # opens after `fail_max` consecutive failures.
        resp = await breakers[prefix].call_async(
            call_upstream,
            request.method,
            upstream_url,
            content=body,
            headers={k: v for k, v in request.headers.items() if k.lower() != "host"},
            params=request.query_params,
        )
        
        latency = time.time() - start_time
        gateway_upstream_latency_seconds.labels(route=prefix).observe(latency)
        status_code = str(resp.status_code)
        gateway_requests_total.labels(route=prefix, status=status_code, fallback=fallback_used).inc()
        
        # How: Explicitly filter out headers that FastAPI/Uvicorn must manage.
        # Why: Passing an original 'content-length' from a service after 
        # httpx has decompressed the body causes a mismatch that triggers 
        # an Internal Server Error in the ASGI server.
        excluded_headers = ["content-length", "content-encoding", "transfer-encoding", "connection"]
        filtered_headers = {
            k: v for k, v in resp.headers.items() 
            if k.lower() not in excluded_headers
        }
        
        return FastAPIResponse(content=resp.content, status_code=resp.status_code, headers=filtered_headers)
    
    except CircuitBreakerError:
        fallback_used = "true"
        # Update global state when a breaker opens
        await update_degradation_level()
        
        if prefix == "users":
            response = await fallback_users()
        elif prefix == "products":
            response = await fallback_products(redis_client, path)
        elif prefix == "orders":
            response = await fallback_orders(redis_client, request_data or {})
        elif prefix == "payments":
            response = await fallback_payments(redis_client, request_data or {})
        else:
            raise HTTPException(status_code=503, detail="No fallback available")
        
        gateway_requests_total.labels(route=prefix, status="fallback", fallback=fallback_used).inc()
        return response
    
    except (httpx.HTTPError, RetryError) as e:
        # Both raw httpx errors and tenacity's RetryError (which wraps the
        # last underlying exception after retries are exhausted) mean the
        # upstream is unreachable. Returning 503 keeps the response code
        # honest; pybreaker has already counted this towards the breaker.
        gateway_requests_total.labels(route=prefix, status="error", fallback=fallback_used).inc()
        raise HTTPException(status_code=503, detail=f"upstream error: {e}")

    except Exception as e:
        gateway_requests_total.labels(route=prefix, status="error", fallback=fallback_used).inc()
        raise HTTPException(status_code=500, detail=f"gateway error: {e}")

def _safe_json(resp: httpx.Response):
    """
    Safely parses JSON response, falling back to raw text.
    This handles cases where upstream returns non-JSON content.
    Implemented to ensure responses are always properly formatted.
    """
    try:
        return resp.json()
    except ValueError:
        return {"raw": resp.text}
