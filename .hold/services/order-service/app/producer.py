import asyncio
import json
import logging
import os
from typing import Optional

from aiokafka import AIOKafkaProducer

log = logging.getLogger("order-service.producer")


class OrderProducer:
    # Producer wrapper encapsulates Kafka lifecycle + send semantics for orders.
    def __init__(self):
        self.bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
        self.topic = os.getenv("ORDERS_TOPIC", "orders")
        self._producer: Optional[AIOKafkaProducer] = None

    async def start(self):
        # Startup creates a producer once so requests can publish quickly.
        # If Kafka is unreachable, reset the slot so the next call retries
        # cleanly instead of using a half-initialised client. Letting the
        # exception propagate lets send_order() fall to the outbox.
        if self._producer is not None:
            return
        producer = AIOKafkaProducer(bootstrap_servers=self.bootstrap)
        try:
            await producer.start()
        except Exception:
            self._producer = None
            raise
        self._producer = producer

    async def stop(self):
        # Shutdown closes producer sockets cleanly.
        if self._producer is not None:
            await self._producer.stop()
            self._producer = None

    async def ping(self):
        # Metadata fetch acts as a lightweight Kafka readiness check.
        await self.start()
        await self._producer.client.fetch_all_metadata()

    async def send_order(self, payload: dict, timeout: float = 1.5):
        # Keyed send preserves partition affinity for same order id events.
        # Wrap in a short timeout so a dead Kafka fails fast — otherwise
        # aiokafka retries internally for ~40s, the gateway times out at 3s,
        # the user sees 503, and the outbox spill never runs.
        await self.start()
        key = payload["id"].encode("utf-8")
        value = json.dumps(payload).encode("utf-8")
        await asyncio.wait_for(
            self._producer.send_and_wait(self.topic, value=value, key=key),
            timeout=timeout,
        )

    def create_outbox_drain_task(self, cache_client):
        # Background drain retries outbox records until Kafka recovers.
        return asyncio.create_task(self._drain_outbox_loop(cache_client))

    async def _drain_outbox_loop(self, cache_client):
        # Loop continuously forwards buffered events to Kafka with retry backoff.
        while True:
            try:
                item = await cache_client.pop_outbox()
            except Exception:
                log.exception("outbox pop failed; backing off")
                await asyncio.sleep(2)
                continue
            if not item:
                await asyncio.sleep(1)
                continue
            try:
                await self.send_order(item)
            except Exception as e:
                # Re-queue the item so we don't drop it, but make sure the
                # failure is visible — silent swallowing here was masking real
                # Kafka problems during demos.
                log.warning(
                    "outbox drain send failed (order=%s): %s; re-queueing",
                    item.get("id"),
                    e,
                )
                try:
                    await cache_client.push_outbox(item)
                except Exception:
                    log.exception(
                        "outbox re-queue failed; order %s dropped",
                        item.get("id"),
                    )
                await asyncio.sleep(2)