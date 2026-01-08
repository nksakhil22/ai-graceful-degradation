import os
from typing import Optional

import psycopg
from psycopg.rows import dict_row


class DatabaseClient:
    # This class wraps Postgres access so handlers can call simple methods
    # instead of repeating connection and SQL logic in endpoint code.
    def __init__(self):
        self.conn: Optional[psycopg.AsyncConnection] = None

    async def connect(self):
        # Open one async connection during app startup for lower per-request cost.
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
        # Close the connection during shutdown so restarts are clean.
        if self.conn and not self.conn.closed:
            await self.conn.close()

    async def ping(self):
        # Lightweight SELECT 1 confirms Postgres connectivity for readiness probe.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute("SELECT 1")
            await cur.fetchone()

    async def get_user(self, user_id: str):
        # Fetching by primary key powers the read contract for /users/{id}.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute(
                "SELECT id, name, NULL::text AS email FROM users WHERE id = %s",
                (user_id,),
            )
            row = await cur.fetchone()
        if not row:
            return None
        return {"id": row["id"], "name": row["name"], "email": row["email"]}

    async def create_user(self, user_id: str, name: str):
        # Upsert supports idempotent create behavior while keeping DB as truth.
        await self.connect()
        async with self.conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO users (id, name)
                VALUES (%s, %s)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name
                RETURNING id, name
                """,
                (user_id, name),
            )
            row = await cur.fetchone()
        return {"id": row["id"], "name": row["name"], "email": None}
