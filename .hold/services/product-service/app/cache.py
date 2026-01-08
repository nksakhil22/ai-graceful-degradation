import json
import os
from typing import Optional

from redis.asyncio import Redis

CATALOG_TTL_SECONDS = 120


class CacheClient:
    # Cache wrapper handles full-catalog and per-product Redis operations.
    def __init__(self):
        self.client: Optional[Redis] = None

    async def connect(self):
        # One client instance is shared to reduce setup cost across requests.
        if self.client is not None:
            return
        self.client = Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            decode_responses=True,
        )

    async def close(self):
        # Closing Redis client frees pooled resources at shutdown.
        if self.client is not None:
            await self.client.close()

    async def ping(self):
        # Ping supports readiness checks of cache dependency.
        await self.connect()
        await self.client.ping()

    async def get_products(self):
        # Full catalog cache accelerates UI list loading on DB outages.
        await self.connect()
        raw = await self.client.get("products:all")
        if not raw:
            return None
        return json.loads(raw)

    async def set_products(self, products: list):
        # Writing one list key enables fast fallback reads for the whole catalog.
        await self.connect()
        await self.client.set("products:all", json.dumps(products), ex=CATALOG_TTL_SECONDS)

    async def get_product(self, product_id: str):
        # Per-product cache supports resilient detail-page rendering.
        await self.connect()
        raw = await self.client.get(f"product:{product_id}")
        if not raw:
            return None
        return json.loads(raw)

    async def set_product(self, product_id: str, product: dict):
        # Per-item TTL balances freshness and outage resilience.
        await self.connect()
        await self.client.set(
            f"product:{product_id}", json.dumps(product), ex=CATALOG_TTL_SECONDS
        )
