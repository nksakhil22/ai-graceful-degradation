import os
from typing import Optional

import psycopg
from psycopg.rows import dict_row


class DatabaseClient:
    # Centralized DB wrapper keeps query logic reusable and easier to test.
    def __init__(self):
        self.conn: Optional[psycopg.AsyncConnection] = None

    async def connect(self):
        # A single connection reused across requests reduces reconnect overhead.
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
        # Clean close prevents connection leaks during rolling restarts.
        if self.conn and not self.conn.closed:
            await self.conn.close()

    async def ping(self):
        # Lightweight query used by readiness endpoint to verify Postgres.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute("SELECT 1")
            await cur.fetchone()

    async def list_products(self, q: str | None = None):
        # Full catalog query backs /products with optional stretch text filtering.
        await self.connect()
        async with self.conn.cursor() as cur:
            if q:
                await cur.execute(
                    """
                    SELECT id, name, price
                    FROM products
                    WHERE lower(name) LIKE %s
                    ORDER BY id
                    """,
                    (f"%{q.lower()}%",),
                )
            else:
                await cur.execute("SELECT id, name, price FROM products ORDER BY id")
            rows = await cur.fetchall()
        return [
            {"id": row["id"], "name": row["name"], "price": _to_price(row["price"])}
            for row in rows
        ]

    async def get_product(self, product_id: str):
        # Primary-key lookup powers /products/{id} contract.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute(
                "SELECT id, name, price FROM products WHERE id = %s",
                (product_id,),
            )
            row = await cur.fetchone()
        if not row:
            return None
        return {"id": row["id"], "name": row["name"], "price": _to_price(row["price"])}


def _to_price(value):
    # Decimal conversion to float keeps JSON responses serializable by default.
    if value is None:
        return None
    return float(value)
