# Troubleshooting

## Compose: service won't start
```bash
docker compose -f infra/compose/docker-compose.yml logs <svc>
docker compose -f infra/compose/docker-compose.yml ps
```

## Compose: port already in use
Edit `.env` and override the `*_PORT` variable, then `make down && make up`.

## K8s: `ImagePullBackOff`
Images are loaded into Kind, not pulled. Re-run:
```bash
./scripts/k8s/build-and-load-images.sh
kubectl -n app rollout restart deploy
```

## K8s: HPA shows `<unknown>` for CPU
metrics-server isn't ready or lacks `--kubelet-insecure-tls` on Kind.
```bash
kubectl -n kube-system logs deploy/metrics-server
```
Re-run `./scripts/k8s/create-cluster.sh` — it patches the flag.

## K8s: AI agent can't call the API
Check RBAC:
```bash
kubectl -n app auth can-i patch deployments/scale \
  --as=system:serviceaccount:app:ai-agent-sa
```
Should print `yes`.

## Kafka (redpanda) not healthy
First boot can take ~30s. Retry `make ps` after a pause; then:
```bash
docker exec kafka rpk cluster health
```
