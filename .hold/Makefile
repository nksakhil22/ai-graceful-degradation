COMPOSE := docker compose -f infra/compose/docker-compose.yml --env-file .env

.PHONY: up down logs ps rebuild restart clean topics test-ai-agent k8s-up k8s-down k8s-monitoring-helm-up k8s-monitoring-helm-down

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps

rebuild:
	$(COMPOSE) build --no-cache

restart:
	$(COMPOSE) restart

clean:
	$(COMPOSE) down -v --remove-orphans

topics:
	./scripts/dev/init-topics.sh

test-ai-agent:
	cd services/ai-agent && python3 -m pytest tests/ -v

k8s-up:
	./scripts/k8s/create-cluster.sh && \
	./scripts/k8s/build-and-load-images.sh && \
	./scripts/k8s/apply-all.sh

k8s-down:
	./scripts/k8s/delete-cluster.sh

k8s-monitoring-helm-up:
	./scripts/k8s/install-monitoring-helm.sh

k8s-monitoring-helm-down:
	./scripts/k8s/uninstall-monitoring-helm.sh
