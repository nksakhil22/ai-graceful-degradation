import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)


def _dsn() -> str:
    host = os.getenv("POSTGRES_HOST", "postgres")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "appdb")
    user = os.getenv("POSTGRES_USER", "appuser")
    password = os.getenv("POSTGRES_PASSWORD", "apppass")
    return f"host={host} port={port} dbname={db} user={user} password={password}"


class DecisionLogger:
    def __init__(self) -> None:
        self._dsn = _dsn()
        self._initialised = False
        self._pool = ConnectionPool(
            conninfo=self._dsn, min_size=1, max_size=4, open=False
        )

    def _init_schema(self) -> None:
        self._pool.open()
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS allocation_decisions (
                        id UUID PRIMARY KEY,
                        timestamp TIMESTAMPTZ NOT NULL,
                        snapshot JSONB NOT NULL,
                        plan JSONB NOT NULL,
                        degradation_level SMALLINT,
                        executed BOOLEAN DEFAULT FALSE,
                        outcome VARCHAR(50)
                    )
                    """
                )
            conn.commit()

            # Defensive migration: older deployments may have VARCHAR here.
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        ALTER TABLE allocation_decisions
                          ALTER COLUMN degradation_level TYPE SMALLINT
                          USING NULLIF(degradation_level, '')::SMALLINT
                        """
                    )
                conn.commit()
            except Exception as e:
                conn.rollback()
                log.warning("degradation_level ALTER skipped: %s", e)

        self._initialised = True

    def close(self) -> None:
        self._pool.close()

    def list_decisions(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self._initialised:
            self._init_schema()
        limit = max(1, min(int(limit), 200))
        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, timestamp, snapshot, plan, degradation_level, executed, outcome
                    FROM allocation_decisions
                    ORDER BY timestamp DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                rows = cur.fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            decision_id, ts, snapshot, plan, level, executed, outcome = row
            out.append(
                {
                    "id": str(decision_id),
                    "ts": ts.isoformat() if ts else None,
                    "snapshot": snapshot,
                    "plan": plan,
                    "degradation_level": level,
                    "executed": executed,
                    "outcome": outcome,
                }
            )
        return out

    def log_decision(
        self,
        snapshot: dict[str, Any],
        plan: dict[str, Any],
        degradation_level: int | None,
        executed: bool,
        outcome: str,
    ) -> str:
        if not self._initialised:
            self._init_schema()

        decision_id = str(uuid.uuid4())
        ts = datetime.now(timezone.utc)

        with self._pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO allocation_decisions
                        (id, timestamp, snapshot, plan, degradation_level, executed, outcome)
                    VALUES
                        (%s, %s, %s::jsonb, %s::jsonb, %s, %s, %s)
                    """,
                    (
                        decision_id,
                        ts,
                        json.dumps(snapshot),
                        json.dumps(plan),
                        degradation_level,
                        executed,
                        outcome[:50],
                    ),
                )
            conn.commit()
        return decision_id
