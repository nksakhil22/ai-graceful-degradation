import asyncio
import json
import os
import random
from typing import Optional

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from psycopg.errors import Error as PsycopgError
from redis.asyncio import Redis
from redis.exceptions import RedisError


class PaymentConsumer:
    # Consumer owns Kafka read/process/publish loop because Kafka is main ingress.
    def __init__(self, db_client, auth_counter, lag_gauge):
        self.db = db_client
        self.auth_counter = auth_counter
        self.lag_gauge = lag_gauge
        self.bootstrap = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
        self.orders_topic = os.getenv("ORDERS_TOPIC", "orders")
        self.payments_topic = os.getenv("PAYMENTS_TOPIC", "payments")
        self._consumer: Optional[AIOKafkaConsumer] = None
        self._producer: Optional[AIOKafkaProducer] = None
        self._redis: Optional[Redis] = None
        self.is_kafka_ready = False

    async def start(self):
        # Startup creates consumer/producer and subscribes to order events.
        if self._consumer is not None:
            return
        self._consumer = AIOKafkaConsumer(
            self.orders_topic,
            bootstrap_servers=self.bootstrap,
            enable_auto_commit=False,
            group_id="payment-service",
            auto_offset_reset="earliest",
        )
        self._producer = AIOKafkaProducer(bootstrap_servers=self.bootstrap)
        self._redis = Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            decode_responses=True,
        )
        await self._producer.start()
        await self._consumer.start()
        self.is_kafka_ready = True

    async def stop(self):
        # Shutdown closes Kafka and Redis clients used by processing loop.
        if self._consumer is not None:
            await self._consumer.stop()
            self._consumer = None
        if self._producer is not None:
            await self._producer.stop()
            self._producer = None
        if self._redis is not None:
            await self._redis.close()
            self._redis = None
        self.is_kafka_ready = False

    def create_background_task(self):
        # Background task keeps consuming orders while HTTP server remains responsive.
        return asyncio.create_task(self.run_loop())

    def create_lag_sampler_task(self, interval_seconds: float = 5.0):
        # Periodic gauge sampler. Without this, kafka_consumer_lag is only
        # updated after a successful message commit — so under no/steady
        # traffic the dashboard's lag bar stays at zero even when a real
        # backlog exists.
        return asyncio.create_task(self._lag_sampler_loop(interval_seconds))

    async def _lag_sampler_loop(self, interval_seconds: float):
        while True:
            try:
                if self.is_kafka_ready and self._consumer is not None:
                    await self._update_lag()
            except Exception:
                # Don't let one bad poll kill the sampler; try again next tick.
                pass
            await asyncio.sleep(interval_seconds)

    async def run_loop(self):
        # Main loop retries Kafka startup with backoff and processes records.
        while True:
            try:
                await self.start()
                await self._consume_once()
            except Exception:
                self.is_kafka_ready = False
                await asyncio.sleep(2)

    async def _consume_once(self):
        # Pulls one record at a time and commits offsets only after DB success.
        message = await self._consumer.getone()
        # Artificial slowdown so a burst of orders produces visible lag on the
        # dashboard. Tunable via PAYMENT_CONSUMER_SLOWDOWN_SECONDS (default 0.5).
        slowdown = float(os.getenv("PAYMENT_CONSUMER_SLOWDOWN_SECONDS", "0.5"))
        if slowdown > 0:
            await asyncio.sleep(slowdown)
        order = json.loads(message.value.decode("utf-8"))
        try:
            status = await self._authorize(order)
            payment_id = f"pay:{order['id']}"
            await self.db.create_payment(payment_id, order["id"], status)
            self.auth_counter.labels(status=status).inc()
            result = {
                "id": payment_id,
                "order_id": order["id"],
                "status": status,
            }
            await self._producer.send_and_wait(
                self.payments_topic,
                key=order["id"].encode("utf-8"),
                value=json.dumps(result).encode("utf-8"),
            )
            await self._consumer.commit()
            await self._update_lag()
        except PsycopgError:
            # Not committing on DB failure guarantees replay after recovery.
            await asyncio.sleep(1)

    async def _authorize(self, order: dict) -> str:
        # Degradation-aware authorization auto-approves small totals in crises.
        amount = self._estimate_order_total(order)
        level = await self._get_degradation_level()
        if level >= 2 and amount < float(os.getenv("AUTO_APPROVE_THRESHOLD", "50")):
            return "authorized"
        return "authorized" if random.random() > 0.2 else "declined"

    async def _get_degradation_level(self) -> int:
        # Reads shared control-plane signal with safe fallback to normal mode.
        try:
            raw = await self._redis.get("system:degradation_level")
            return int(raw) if raw is not None else 0
        except (RedisError, ValueError):
            return 0

    @staticmethod
    def _estimate_order_total(order: dict) -> float:
        # Demo-only total estimate gives a numeric basis for degradation policy.
        items = order.get("items", [])
        return sum(float(item.get("qty", 0)) * 10.0 for item in items)

    async def _update_lag(self):
        # Lag gauge reports broker high-water minus committed position for dashboards.
        partitions = self._consumer.assignment()
        total_lag = 0
        for tp in partitions:
            highwater = await self._consumer.end_offsets([tp])
            committed = await self._consumer.committed(tp)
            latest = highwater.get(tp, 0)
            current = committed or 0
            total_lag += max(latest - current, 0)
        self.lag_gauge.labels(topic=self.orders_topic).set(total_lag)
