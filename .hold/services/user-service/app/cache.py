import json
import os
from typing import Optional

from redis.asyncio import Redis

USER_TTL_SECONDS = 60


class CacheClient:
    # This class encapsulates Redis interactions to keep caching concerns
    # isolated from API handlers and easier to adjust independently.
    def __init__(self):
        self.client: Optional[Redis] = None

    async def connect(self):
        # Create one Redis client at startup for efficient connection reuse.
        if self.client is not None:
            return
        self.client = Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            decode_responses=True,
        )

    async def close(self):
        # Closing Redis client releases pooled sockets on shutdown.
        if self.client is not None:
            await self.client.close()

    async def ping(self):
        # Ping is used by readiness checks to verify Redis is reachable.
        await self.connect()
        await self.client.ping()

    async def get_user(self, user_id: str):
        # User records are serialized JSON under user:{id} for fast cache reads.
        await self.connect()
        payload = await self.client.get(f"user:{user_id}")
        if not payload:
            return None
        return json.loads(payload)

    async def set_user(self, user_id: str, user: dict):
        # TTL keeps cache fresh while reducing DB traffic for hot reads.
        await self.connect()
        await self.client.set(
            f"user:{user_id}", json.dumps(user), ex=USER_TTL_SECONDS
        )

    async def get_degradation_level(self) -> int:
        # Shared degradation level from gateway controls write shedding behavior.
        await self.connect()
        raw_level = await self.client.get("system:degradation_level")
        if raw_level is None:
            return 0
        try:
            return int(raw_level)
        except ValueError:
            return 0
