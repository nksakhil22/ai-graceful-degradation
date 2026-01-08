import os
from typing import Optional

import psycopg
from psycopg.rows import dict_row


class DatabaseClient:
    # DB wrapper centralizes payment persistence and idempotent upserts.
    def __init__(self):
        self.conn: Optional[psycopg.AsyncConnection] = None

    async def connect(self):
        # One shared async connection keeps consumer processing efficient.
        if self.conn and not self.conn.closed:
            return
        self.conn = await psycopg.AsyncConnection.connect(
            host=os.getenv("POSTGRES_HOST", "localhost"),
            port=os.getenv("POSTGRES_PORT", "5432"),
            dbname=os.getenv("POSTGRES_DB", "app"),
            user=os.getenv("POSTGRES_USER", "postgres"),
            password=os.getenv("POSTGRES_PASSWORD", "postgres"),
            autocommit=True,
            row_factory=dict_row,
        )

    async def close(self):
        # Explicit close avoids leaked database connections at shutdown.
        if self.conn and not self.conn.closed:
            await self.conn.close()

    async def ping(self):
        # SELECT 1 is sufficient for readiness dependency checks.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute("SELECT 1")
            await cur.fetchone()

    async def create_payment(self, payment_id: str, order_id: str, status: str):
        # On-conflict keeps inserts idempotent for Kafka replay scenarios.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO payments (id, order_id, status)
                VALUES (%s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (payment_id, order_id, status),
            )

    async def get_payment(self, payment_id: str):
        # Query powers GET /payments/{id} contract for visibility/debugging.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute(
                "SELECT id, order_id, status FROM payments WHERE id = %s",
                (payment_id,),
            )
            row = await cur.fetchone()
        if not row:
            return None
        return {"id": row["id"], "order_id": row["order_id"], "status": row["status"]}
