import json
import os
from typing import Optional

from redis.asyncio import Redis
from redis.exceptions import RedisError


class CacheClient:
    # Redis handles degradation signals plus outbox buffering when Kafka is down.
    def __init__(self):
        self.client: Optional[Redis] = None

    async def connect(self):
        # Startup connection reuses one client for lower runtime overhead.
        if self.client is not None:
            return
        self.client = Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            decode_responses=True,
        )

    async def close(self):
        # Client close frees pooled sockets during service shutdown.
        if self.client is not None:
            await self.client.close()

    async def get_degradation_level_safe(self) -> int:
        # Safe accessor defaults to normal mode when Redis is unavailable/bad.
        try:
            await self.connect()
            raw = await self.client.get("system:degradation_level")
            return int(raw) if raw is not None else 0
        except (RedisError, ValueError):
            return 0

    async def push_outbox(self, payload: dict):
        # Outbox list stores events that must be replayed to Kafka later.
        await self.connect()
        await self.client.rpush("orders:outbox", json.dumps(payload))

    async def pop_outbox(self):
        # Popping from head preserves FIFO ordering during drain operations.
        await self.connect()
        raw = await self.client.lpop("orders:outbox")
        if not raw:
            return None
        return json.loads(raw)

    async def push_emergency_order(self, payload: dict):
        # Emergency buffer enables level-3 acceptance when DB is unreachable.
        await self.connect()
        await self.client.rpush("orders:emergency", json.dumps(payload))
