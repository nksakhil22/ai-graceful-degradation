# Local development

## Prerequisites
- Docker + Docker Compose v2
- `make`
- (load testing) `k6`

## First-time setup
```bash
cp .env.example .env
make up
./scripts/dev/init-topics.sh   # create Kafka topics
./scripts/dev/init-db.sh       # create tables
```

## Everyday commands
| Command | Purpose |
|---|---|
| `make up` | Build + start full stack |
| `make down` | Stop stack |
| `make clean` | Stop + remove volumes |
| `make logs` | Tail logs |
| `make ps` | Show state |
| `make rebuild` | Rebuild images no-cache |

## Service URLs
- Frontend: http://localhost:3000
- API Gateway: http://localhost:8080
- AI Agent: http://localhost:8010
- Postgres: localhost:5432 (`appuser` / `apppass`)
- Redis: localhost:6379
- Kafka (redpanda): localhost:9092

## Smoke test
```bash
curl http://localhost:8080/users/1
curl http://localhost:8080/products/
curl -X POST http://localhost:8080/orders/
curl http://localhost:8010/status
```
