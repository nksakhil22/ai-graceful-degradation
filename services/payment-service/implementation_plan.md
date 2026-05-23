# payment-service — implementation plan (Person 2)

Consumes orders from Kafka, authorises payment, writes payment records.

## Contract

| Endpoint | Method | Contract |
|---|---|---|
| `/health/live` | GET | 200 always |
| `/health/ready` | GET | 503 if Postgres/Kafka down |
| `/metrics` | GET | Prometheus format |
| `/payments/{id}` | GET | `{id, order_id, status}` or 404 |
| `/payments` | POST | manual trigger for testing (not the prod path) |

Note: the **main entry point is Kafka**, not HTTP. HTTP is for reads + tests.

## Dependencies
- Postgres, Kafka (topics `orders`, `payments`)
- Conceptually depends on order-service emitting to `orders`, but communication is via Kafka only

## Implementation steps

### 1. Data layer
Table `payments (id TEXT PRIMARY KEY, order_id TEXT, status TEXT)`.
Statuses: `authorized | declined | pending`.

### 2. Kafka consumer (`app/consumer.py`)
- Subscribe to `orders`
- For each message: simulate payment (random success/failure is fine for demo), insert `payments` row, produce result to `payments` topic
- Run as background task from FastAPI `lifespan`

### 3. Idempotency
Use the order `id` as the payment row's primary key seed (`pay:{order_id}`). If a duplicate message arrives, on-conflict-do-nothing. Kafka can replay — this matters.

### 4. Fallback behavior
- Kafka down → consumer retries with backoff. `/health/ready` = 503.
- Postgres down → messages stay unacked so they replay after recovery. Do **not** commit offsets on DB failure.
- DegradationLevel ≥ 2 → auto-approve small orders (`< $N`), only call the (mock) upstream for larger ones.

### 5. Metrics
Include queue-depth / consumer-lag gauge — P3 will want it for dashboards:
```
kafka_consumer_lag{topic="orders"}
payment_authorizations_total{status="authorized|declined"}
```

## Run
```bash
make up
./scripts/dev/init-topics.sh
# Trigger via order-service
curl -X POST http://localhost:8003/orders -d '{"user_id":"1","items":[]}'
# Verify payment was created
docker exec postgres psql -U appuser -d appdb -c "select * from payments;"
```

## Definition of done
- An order POST results in a payment row within a few seconds [DONE]
- Stop Postgres mid-flight → messages replay after recovery (no lost payments)
- Consumer-lag metric visible
