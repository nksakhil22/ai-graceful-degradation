import os
from typing import Optional

import psycopg
from psycopg.rows import dict_row


class DatabaseClient:
    # Database access is centralized here so endpoint code stays business-focused.
    def __init__(self):
        self.conn: Optional[psycopg.AsyncConnection] = None

    async def connect(self):
        # A shared async connection minimizes setup overhead per order request.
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
        # Closing DB resources on shutdown avoids leaked sockets in containers.
        if self.conn and not self.conn.closed:
            await self.conn.close()

    async def ping(self):
        # SELECT 1 is a minimal readiness probe for Postgres reachability.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute("SELECT 1")
            await cur.fetchone()

    async def create_order(self, order_id: str, user_id: str, status: str):
        # Inserts queue-state orders before emitting Kafka so writes are durable.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO orders (id, user_id, status)
                VALUES (%s, %s, %s)
                """,
                (order_id, user_id, status),
            )

    async def get_order(self, order_id: str):
        # Reads drive GET /orders/{id} polling responses for clients.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute(
                "SELECT id, user_id, status FROM orders WHERE id = %s", (order_id,)
            )
            row = await cur.fetchone()
        if not row:
            return None
        return {"id": row["id"], "user_id": row["user_id"], "status": row["status"]}
