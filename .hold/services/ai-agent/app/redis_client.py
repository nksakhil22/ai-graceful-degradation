from __future__ import annotations

import logging
import os
import time
from typing import Optional

from redis.asyncio import Redis
from redis.exceptions import RedisError

log = logging.getLogger("ai-agent.redis")

DEGRADATION_KEY = "system:degradation_level"
DEGRADATION_CHANNEL = "degradation_changes"
COOLDOWN_KEY_PREFIX = "ai-agent:cooldown:"


class AgentRedis:
    """
    Wraps the bits of Redis the agent needs:
      - degradation level write + pub/sub event
      - persisted cooldown timestamps (survive restarts)

    All methods are best-effort: if Redis is unreachable we fall back to local
    in-memory state and keep the control loop running.
    """

    def __init__(self):
        self.host = os.getenv("REDIS_HOST", "redis")
        self.port = int(os.getenv("REDIS_PORT", "6379"))
        self.client: Optional[Redis] = None
        self._local_cooldowns: dict[str, float] = {}
        self._connected = False

    async def connect(self) -> None:
        """
        Idempotent connect/reconnect. Safe to call on every operation.

        Previously this short-circuited when `self.client` was already set,
        which meant a single startup-time failure left `_connected = False`
        forever — even after Redis came back up. We now retry the ping until
        it succeeds, flipping `_connected` back to True so callers (and the
        dashboard's redis_connected indicator) recover automatically.
        """
        if self._connected and self.client is not None:
            return
        try:
            if self.client is None:
                self.client = Redis(host=self.host, port=self.port, decode_responses=True)
            await self.client.ping()
            if not self._connected:
                log.info("redis connected (%s:%s)", self.host, self.port)
            self._connected = True
        except RedisError as e:
            if self._connected:
                log.warning("redis lost connection: %s", e)
            else:
                log.debug("redis still unreachable: %s", e)
            self._connected = False

    async def close(self) -> None:
        if self.client is not None:
            try:
                await self.client.close()
            except RedisError:
                pass

    # ---------------- degradation level ----------------

    async def get_degradation_level(self) -> int:
        # Lazily re-attempt connect so transient startup races recover on
        # their own without requiring a pod restart.
        if not self._connected or self.client is None:
            await self.connect()
        if not self._connected or self.client is None:
            return 0
        try:
            raw = await self.client.get(DEGRADATION_KEY)
            return int(raw) if raw is not None else 0
        except (RedisError, ValueError):
            self._connected = False
            return 0

    async def set_degradation_level(self, level: int) -> bool:
        """
        Sets the system-wide degradation level and publishes a `degradation_changes`
        event with the new value. Returns True iff the level actually changed.
        """
        level = int(level)
        if not self._connected or self.client is None:
            return False
        try:
            previous = await self.client.get(DEGRADATION_KEY)
            prev_int = int(previous) if previous is not None else 0
            if prev_int == level:
                return False
            await self.client.set(DEGRADATION_KEY, str(level))
            await self.client.publish(DEGRADATION_CHANNEL, str(level))
            return True
        except (RedisError, ValueError) as e:
            log.warning("set_degradation_level failed: %s", e)
            return False

    # ---------------- cooldown ----------------

    async def record_action(self, deployment: str, ttl_seconds: int) -> None:
        # Use a TTL key so expiry handles cooldown windows for free.
        key = f"{COOLDOWN_KEY_PREFIX}{deployment}"
        ttl = max(1, int(ttl_seconds))
        if self._connected and self.client is not None:
            try:
                await self.client.set(key, str(time.time()), ex=ttl)
                return
            except RedisError:
                pass
        # local fallback
        self._local_cooldowns[deployment] = time.time() + ttl

    async def cooldown_remaining(self, deployment: str) -> int:
        key = f"{COOLDOWN_KEY_PREFIX}{deployment}"
        if self._connected and self.client is not None:
            try:
                ttl = await self.client.ttl(key)
                return max(0, int(ttl)) if ttl and ttl > 0 else 0
            except RedisError:
                pass
        expires = self._local_cooldowns.get(deployment)
        if not expires:
            return 0
        remaining = expires - time.time()
        if remaining <= 0:
            self._local_cooldowns.pop(deployment, None)
            return 0
        return int(remaining)

    async def cooldowns_snapshot(self, deployments: list[str]) -> dict[str, int]:
        return {d: await self.cooldown_remaining(d) for d in deployments}

    # ---------------- outbox / pending queues ----------------

    async def queue_sizes(self) -> dict[str, int]:
        """
        Best-effort LLEN of the demo queues:
          - orders:outbox  → grows when order-service publishes fail (kafka down)
          - orders:pending → grows when the gateway's orders fallback fires
        Returns zeros if Redis is unreachable; the loop continues with safe values.
        """
        out = {"orders_outbox": 0, "orders_pending": 0}
        if not self._connected or self.client is None:
            await self.connect()
        if not self._connected or self.client is None:
            return out
        try:
            out["orders_outbox"] = int(await self.client.llen("orders:outbox"))
            out["orders_pending"] = int(await self.client.llen("orders:pending"))
        except RedisError:
            self._connected = False
        return out

    @property
    def connected(self) -> bool:
        return self._connected
