# api-gateway — implementation plan (Person 2)

The central resilience point. Owns circuit breakers, the shared `DegradationLevel`, and fallback routing.

Current state: simple httpx reverse proxy. You'll upgrade it into a resilience-aware gateway.

## Contract

| Endpoint | Method | Contract |
|---|---|---|
| `/health/live` | GET | 200 |
| `/health/ready` | GET | 200 if Redis reachable (needed for degradation state) |
| `/metrics` | GET | Prometheus format |
| `/status` | GET | `{degradation_level, breakers:{users:{state,failures}, ...}}` |
| `/<prefix>/...` | * | Proxy to matching service with circuit breaker + fallback |

## Dependencies
- Redis (for `DegradationLevel` + breaker state, if you choose to persist it)
- Backend services (user/product/order/payment)

## Implementation steps

### 1. Circuit breakers with tenacity or pybreaker
Use `pybreaker` for classic breaker semantics (closed/open/half-open) — simpler than rolling your own with `tenacity`. Per-upstream instance:
```python
from pybreaker import CircuitBreaker
breakers = {
  "users":    CircuitBreaker(fail_max=5, reset_timeout=30),
  "products": CircuitBreaker(fail_max=5, reset_timeout=30),
  "orders":   CircuitBreaker(fail_max=3, reset_timeout=60),
  "payments": CircuitBreaker(fail_max=3, reset_timeout=60),
}
```
Wrap each upstream call. On `CircuitBreakerError` → fallback handler.

### 2. Fallback handlers (`app/fallbacks.py`)
| Prefix | Fallback |
|---|---|
| `users` | Return "guest" user object `{id, name:"guest", guest:true}` |
| `products` | Serve from Redis cache populated by product-service |
| `orders` | Respond 202 + queue request payload into Redis list `orders:pending` |
| `payments` | Respond 202 + mark order as `status=pending_manual` |

Attach header `x-fallback: <kind>` on fallback responses.

### 3. DegradationLevel
Single source of truth — Redis key `system:degradation_level`, int 0–3.
- Gateway **sets** the level based on breaker states (simple rule: # open breakers → level)
- Backend services **read** it to adjust their own behavior
- AI agent can also set it (P3)

Publish changes via Redis Pub/Sub channel `degradation_changes` for the frontend.

### 4. Metrics
```
gateway_requests_total{route, status, fallback="true|false"}
gateway_upstream_latency_seconds{route}
gateway_breaker_state{route, state}  # gauge 0=closed, 1=half_open, 2=open
gateway_degradation_level            # gauge
```

### 5. `/status` endpoint
The frontend will hit this every 1–2 seconds. Return everything the dashboard needs:
```json
{
  "degradation_level": 1,
  "breakers": {
    "users":    {"state":"closed", "failures":0},
    "products": {"state":"open",   "failures":5},
    ...
  },
  "fallbacks_active": ["products"]
}
```

### 6. Timeouts and retries
- httpx timeout: 2s connect, 3s read
- tenacity: 1 retry on connect errors only (no retries on 5xx — let the breaker handle it)

## Run
```bash
make up
curl http://localhost:8080/users/1
docker stop user-service   # simulate failure
for i in 1 2 3 4 5 6; do curl -s http://localhost:8080/users/$i; echo; done
curl http://localhost:8080/status
```

## Definition of done
- Killing a backend trips its breaker within ~5 requests
- Fallback response is served with `x-fallback` header
- `/status` reflects breaker states in real time
- DegradationLevel moves up as breakers open (and back down as they close)
