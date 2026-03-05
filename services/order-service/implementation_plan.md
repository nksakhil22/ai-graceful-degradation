# order-service — implementation plan (Person 2)

Write-heavy service. Accepts orders, persists them, emits a Kafka event for payment.

## Contract

| Endpoint | Method | Contract |
|---|---|---|
| `/health/live` | GET | 200 always |
| `/health/ready` | GET | 503 if Postgres **or** Kafka down |
| `/metrics` | GET | Prometheus format |
| `/orders` | POST | `{user_id, items:[{product_id, qty}]}` → `{id, status}` |
| `/orders/{id}` | GET | `{id, user_id, status}` or 404 |

## Dependencies
- Postgres, Redis, Kafka (Redpanda) — all scaffolded by P1
- Topic `orders` — created by `./scripts/dev/init-topics.sh`

## Implementation steps

### 1. Data layer
Table `orders (id TEXT PRIMARY KEY, user_id TEXT, status TEXT)`.
Statuses: `queued → confirmed | failed`.

### 2. Kafka producer (`app/producer.py`)
- Use `aiokafka.AIOKafkaProducer`
- On `POST /orders`:
  1. Insert row with `status=queued`
  2. Produce to topic `orders` with key `order.id`, payload `{id, user_id, items, ts}`
  3. Return `{id, status: "queued"}`

### 3. Fallback — this is the interesting one
If Kafka is down, **don't fail the request**:
- Write order to Postgres with `status=queued`
- Also push to Redis list `orders:outbox` (transactional outbox pattern, poor man's version)
- Background task drains `orders:outbox` → Kafka when Kafka is back
- Response header: `x-degraded: kafka-down`

If Postgres is down:
- Reject with 503 (can't safely accept orders without persistence)
- Unless `DegradationLevel ≥ 3` (emergency mode) — then accept to Redis only and flag `x-degraded: postgres-down`

### 4. Metrics + logging
Same pattern as user-service.

### 5. DegradationLevel-aware behavior
Read `system:degradation_level` from Redis (owned by gateway). Behavior table:

| Level | Behavior |
|---|---|
| 0 normal | DB + Kafka |
| 1 degraded | DB + Kafka, extended timeouts |
| 2 critical | DB only, queue to Redis outbox, async confirm |
| 3 emergency | Accept to Redis only, warn user |

## Run
```bash
make up
./scripts/dev/init-topics.sh
curl -X POST http://localhost:8003/orders -H 'content-type: application/json' \
  -d '{"user_id":"1","items":[{"product_id":"p1","qty":2}]}'
```

## Definition of done
- Orders persist to Postgres and a Kafka message is produced [DONE]
- Stop Kafka → orders still accepted, drained from Redis outbox when Kafka returns [DONE]
- `/metrics` scrapable
