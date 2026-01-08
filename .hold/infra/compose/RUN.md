# infra/compose — Local Docker Compose stack

Brings up the full local platform: Postgres, Redis, Kafka (Redpanda), all 4 backend services, api-gateway, ai-agent, and frontend.

## Dependencies
- **Docker** and **Docker Compose v2** (`docker compose version`)
- A populated `.env` file at repo root (copy from `.env.example`)

## Run (recommended: from repo root via Makefile)
```bash
cd /home/nikhilghind/personal/projects/ai_graceful_degradation
cp .env.example .env
make up                       # build + start everything
./scripts/dev/wait-for-deps.sh
./scripts/dev/init-topics.sh  # create Kafka topics
./scripts/dev/init-db.sh      # create Postgres tables
make ps
```

## Run directly with docker compose
If you prefer not to use `make`:
```bash
cd /home/nikhilghind/personal/projects/ai_graceful_degradation
cp .env.example .env
docker compose -f infra/compose/docker-compose.yml --env-file .env up -d --build
docker compose -f infra/compose/docker-compose.yml --env-file .env ps
```

## Bring up only specific services
```bash
docker compose -f infra/compose/docker-compose.yml --env-file .env up -d postgres redis kafka
docker compose -f infra/compose/docker-compose.yml --env-file .env up -d user-service api-gateway
```

## Verify
```bash
curl http://localhost:8080/users/1
curl http://localhost:8010/status
open http://localhost:3000
```

## Tear down
```bash
make down           # stop containers, keep volumes
make clean          # stop + delete volumes (fresh DB next time)
```

## Service URLs
See `docs/runbooks/ports.md`.
