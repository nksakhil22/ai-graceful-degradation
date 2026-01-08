from __future__ import annotations

import time
from collections import deque
from typing import Any, Deque


class RulesEngine:
    """
    Deterministic fallback allocator used when the LLM has failed two ticks in a row.

    Maintains a small sliding window of CPU samples per deployment so we can
    apply the "CPU > 80% for 2 minutes" rule from implementation_plan.md §5.
    """

    def __init__(self, min_replicas: int, max_replicas: int, cpu_window_seconds: int = 120):
        self.min_replicas = min_replicas
        self.max_replicas = max_replicas
        self.cpu_window_seconds = cpu_window_seconds
        # deployment -> deque[(monotonic_ts, cpu_fraction)]
        self._cpu_history: dict[str, Deque[tuple[float, float]]] = {}

    def _record_cpu(self, deployment: str, cpu: float | None) -> None:
        if cpu is None:
            return
        now = time.monotonic()
        history = self._cpu_history.setdefault(deployment, deque())
        history.append((now, cpu))
        cutoff = now - self.cpu_window_seconds
        while history and history[0][0] < cutoff:
            history.popleft()

    def _cpu_sustained_above(self, deployment: str, threshold: float) -> bool:
        history = self._cpu_history.get(deployment)
        if not history:
            return False
        now = time.monotonic()
        if (now - history[0][0]) < self.cpu_window_seconds * 0.9:
            return False  # not enough samples yet
        return all(sample >= threshold for _, sample in history)

    def plan(self, snapshot: dict[str, Any], reason: str) -> dict[str, Any]:
        services: dict[str, dict[str, Any]] = snapshot.get("services") or {}
        current_level = int(snapshot.get("degradation_level") or 0)

        scale_actions: list[dict[str, Any]] = []
        worst_signal = 0  # 0 normal, 1 degraded, 2 critical, 3 emergency

        for name, m in services.items():
            replicas = int(m.get("replicas") or self.min_replicas)
            p95 = m.get("p95_ms")  # ms
            err = m.get("err_rate")  # fraction 0..1
            cpu = m.get("cpu")  # cores or fraction; treat as fraction
            self._record_cpu(name, cpu)

            target: int | None = None

            # spec §5: p95 > 500ms → scale up by 1
            if isinstance(p95, (int, float)) and p95 > 500 and replicas < self.max_replicas:
                target = replicas + 1

            # spec §5: cpu > 80% sustained for 2 minutes → scale up by 1
            if self._cpu_sustained_above(name, 0.8) and replicas < self.max_replicas:
                target = max(target or replicas + 1, replicas + 1)

            # spec §5: cpu < 20% and replicas > 1 → scale down by 1
            if (
                isinstance(cpu, (int, float))
                and cpu < 0.2
                and replicas > self.min_replicas
                and target is None
            ):
                target = replicas - 1

            if target is not None and target != replicas:
                target = max(self.min_replicas, min(self.max_replicas, target))
                if target != replicas:
                    scale_actions.append({"deployment": name, "replicas": target})

            # spec §5: error_rate > 10% → degradation_level += 1
            if isinstance(err, (int, float)) and err > 0.10:
                worst_signal = max(worst_signal, 2)
            elif isinstance(p95, (int, float)) and p95 > 800:
                worst_signal = max(worst_signal, 2)
            elif isinstance(p95, (int, float)) and p95 > 500:
                worst_signal = max(worst_signal, 1)

        # Step the existing level toward the worst signal (don't overshoot).
        target_level = max(current_level, worst_signal) if worst_signal else current_level
        if worst_signal > current_level:
            target_level = min(3, current_level + 1)
        target_level = max(0, min(3, target_level))

        # Cap at 3 scale entries to satisfy validator.
        if len(scale_actions) > 3:
            scale_actions = scale_actions[:3]

        return {
            "degradation_level": target_level,
            "scale": scale_actions,
            "reasoning": f"rules-fallback:{reason}",
            "cooldown_seconds": 60,
        }
