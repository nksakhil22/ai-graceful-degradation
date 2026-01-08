# product-service — implementation plan (Person 2)

Read-heavy catalog service. Same shape as user-service — start by copying that service's patterns.

## Contract

| Endpoint | Method | Contract |
|---|---|---|
| `/health/live` | GET | 200 always |
| `/health/ready` | GET | 503 if Postgres/Redis down |
| `/metrics` | GET | Prometheus format |
| `/products` | GET | `[{id, name, price?}, ...]` |
| `/products/{id}` | GET | `{id, name, price?}` or 404 |

## Dependencies
- Postgres, Redis (scaffolded by P1)

## Implementation steps

### 1. Data layer
- Table `products (id TEXT PRIMARY KEY, name TEXT, price NUMERIC)`
- `list_products()`, `get_product(id)` in `app/db.py`

### 2. Redis cache
- Full catalog cached under key `products:all`, TTL 120s
- Per-product cache `product:{id}`, TTL 120s
- Warm the catalog cache on startup (best-effort)

### 3. Readiness + metrics
Same pattern as user-service. See `services/user-service/implementation_plan.md`.

### 4. Fallback behavior
This is the **most important fallback** for the demo — the catalog should *always* render something:
- DB down → serve from Redis
- Redis also down → serve a baked-in static list (last-resort)
- On degraded response, attach header `x-degraded: <cache|static>` so the gateway can report it

### 5. Search/filter (stretch)
Not needed for Week 1. If time allows, add `?q=` text filter.

## Run
```bash
make up
curl http://localhost:8002/products
```

## Definition of done
- Stop Postgres → `/products` still returns (from cache) [DONE]
- Stop Postgres **and** Redis → `/products` returns the static list [DONE]
- Prometheus sees metrics via scrape annotation [DONE?]
