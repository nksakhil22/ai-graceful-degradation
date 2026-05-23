# Ports and service names

| Component | Host port | Container port | Internal DNS (Compose) | Internal DNS (K8s) |
|---|---:|---:|---|---|
| API Gateway | 8080 | 8080 | api-gateway | api-gateway.app.svc |
| User Service | 8001 | 8000 | user-service | user-service.app.svc |
| Product Service | 8002 | 8000 | product-service | product-service.app.svc |
| Order Service | 8003 | 8000 | order-service | order-service.app.svc |
| Payment Service | 8004 | 8000 | payment-service | payment-service.app.svc |
| AI Agent | 8010 | 8000 | ai-agent | ai-agent.app.svc |
| Frontend | 3000 | 3000 | frontend | frontend.app.svc |
| Postgres | 5432 | 5432 | postgres | postgres.app.svc |
| Redis | 6379 | 6379 | redis | redis.app.svc |
| Kafka | 9092 | 9092 | kafka | kafka.app.svc |
