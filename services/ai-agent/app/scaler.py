import logging
import os
from typing import Any

from .promql import PrometheusQueryClient

log = logging.getLogger("ai-agent.scaler")

MANAGED = os.getenv(
    "AI_AGENT_MANAGED_DEPLOYMENTS",
    "user-service,product-service,order-service,payment-service",
).split(",")

# Deployments the agent OBSERVES (reads metrics + replica state for) but does
# NOT scale. Includes the platform components themselves so the dashboard can
# render real CPU / mem / replica counts for them. The scaling allowlist
# stays `managed` — the validator rejects writes outside it.
OBSERVED_EXTRA = os.getenv(
    "AI_AGENT_OBSERVED_EXTRA",
    "api-gateway,ai-agent",
).split(",")


class Scaler:
    """
    Thin wrapper around the Kubernetes API.

    In-cluster: uses the mounted ServiceAccount token.
    Local dev (no K8s): degrades to a no-op while still running the loop so the
    rest of the system can exercise /status and /health endpoints.
    """

    def __init__(self, namespace: str):
        self.namespace = namespace
        self.prom = PrometheusQueryClient()
        self.min_replicas = int(os.getenv("AI_AGENT_MIN_REPLICAS", "1"))
        self.max_replicas = int(os.getenv("AI_AGENT_MAX_REPLICAS", "10"))
        self.managed = {name.strip() for name in MANAGED if name.strip()}
        self.observed = self.managed | {n.strip() for n in OBSERVED_EXTRA if n.strip()}
        self.available = False
        self.apps = None
        self.core = None
        try:
            from kubernetes import client, config  # type: ignore

            try:
                config.load_incluster_config()
            except Exception:
                config.load_kube_config()
            self.apps = client.AppsV1Api()
            self.core = client.CoreV1Api()
            self.available = True
            log.info("kubernetes client initialised (ns=%s)", namespace)
        except Exception as e:
            log.warning("kubernetes client unavailable, running in no-op mode: %s", e)

    def observe(self) -> list[dict]:
        if not self.available:
            return []
        out = []
        for name in self.observed:
            try:
                d = self.apps.read_namespaced_deployment(name, self.namespace)
                out.append(
                    {
                        "name": name,
                        "replicas": d.spec.replicas,
                        "ready": d.status.ready_replicas or 0,
                    }
                )
            except Exception as e:
                out.append({"name": name, "error": str(e)})
        return out

    def scale(self, deployment: str, replicas: int) -> dict[str, Any]:
        if not self.available:
            return {"scaled": False, "deployment": deployment, "reason": "no k8s client"}
        if deployment not in self.managed:
            return {"scaled": False, "deployment": deployment, "reason": "not managed"}
        if replicas < self.min_replicas or replicas > self.max_replicas:
            return {"scaled": False, "deployment": deployment, "reason": "out of bounds"}
        body = {"spec": {"replicas": replicas}}
        try:
            self.apps.patch_namespaced_deployment_scale(deployment, self.namespace, body)
            return {"scaled": True, "deployment": deployment, "replicas": replicas}
        except Exception as e:
            return {"scaled": False, "deployment": deployment, "reason": str(e)}
