# user-service — implementation plan (Person 2)

Read-heavy service. Owns user records. Cache in Redis, persist in Postgres.

## Contract (what other people depend on)

| Endpoint | Method | Contract |
|---|---|---|
| `/health/live` | GET | 200 if process alive. Never touch deps. |
| `/health/ready` | GET | 200 only if Postgres + Redis reachable. 503 otherwise. |
| `/metrics` | GET | Prometheus text format. (Required by P3 — end of Week 1.) |
| `/users/{id}` | GET | `{id, name, email?}`. 404 if missing. |

Keep response shapes stable — the api-gateway and frontend will depend on them.

## Dependencies (already scaffolded by P1)
- Postgres at `$POSTGRES_HOST:$POSTGRES_PORT`, DB `$POSTGRES_DB`, user/password from `app-secrets`
- Redis at `$REDIS_HOST:$REDIS_PORT`
- Env vars injected via `envFrom` (ConfigMap + Secret) in K8s; same names in Compose

## Implementation steps

### 1. Data layer
- Add SQLAlchemy or `psycopg` async code in `app/db.py`
- Define `users` table matching `scripts/dev/init-db.sh` (`id TEXT PRIMARY KEY, name TEXT`)
- Add a `get_user(id)` + `create_user(id, name)` function
- Add migrations (or keep `init-db.sh` as truth for the demo)

### 2. Redis cache
- In `app/cache.py`, wrap `redis.asyncio`
- Cache key: `user:{id}`, TTL 60s
- `get_user` flow: cache-lookup → on miss, DB read → write-back

### 3. Readiness probe logic
- Replace the current hard-coded `/health/ready` with a check that pings Postgres and Redis
- Return 503 with body `{reason: "postgres unreachable"}` if either fails

### 4. Metrics
Add `prometheus-client`:
```python
from prometheus_client import Counter, Histogram, make_asgi_app
REQS = Counter("user_service_requests_total", "reqs", ["endpoint", "status"])
LAT = Histogram("user_service_request_seconds", "latency", ["endpoint"])
app.mount("/metrics", make_asgi_app())
```
Wrap handlers with timing.

### 5. Fallback behavior (graceful degradation)
On DB failure:
- If cache has the key → return cached value with header `x-degraded: cache`
- Else → return 503 with `{error: "upstream unavailable"}`

Read the `DegradationLevel` from Redis key `system:degradation_level` (owned by api-gateway). When level ≥ 2, skip DB writes entirely.

### 6. Structured logging
One JSON line per request: `{ts, service, endpoint, status, latency_ms, trace_id?}`.

## Run
See `RUN.md`. Dev loop:
```bash
make up
curl http://localhost:8001/users/1
curl http://localhost:8001/metrics | head
```

## Definition of done
- `/metrics` scrapable (P3 can see it in Prometheus) [DONE?]
- `/health/ready` flips to 503 when Postgres is stopped (`docker stop postgres`) [DONE]
- Cached read works end-to-end (stop Postgres, existing IDs still return, new IDs 503) [DONE]
