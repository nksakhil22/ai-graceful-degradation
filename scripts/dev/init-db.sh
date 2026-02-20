#!/usr/bin/env bash
# Create schema + seed dummy rows in the appdb database.
#
# Works against either:
#   - Docker Compose (default — `docker exec postgres`)
#   - Kubernetes        (export RUNTIME=k8s, or auto-detected if `kubectl -n app
#                        get deploy/postgres` succeeds and docker compose isn't
#                        running)
#
# Override with: RUNTIME=docker|k8s ./scripts/dev/init-db.sh
set -euo pipefail

source .env 2>/dev/null || true
: "${POSTGRES_USER:=appuser}"
: "${POSTGRES_DB:=appdb}"
: "${RUNTIME:=}"

# ----- pick a runtime --------------------------------------------------------

if [ -z "$RUNTIME" ]; then
  if docker exec postgres true >/dev/null 2>&1; then
    RUNTIME=docker
  elif command -v kubectl >/dev/null 2>&1 && \
       kubectl -n app get deploy/postgres >/dev/null 2>&1; then
    RUNTIME=k8s
  else
    echo "ERROR: cannot find a postgres container (compose) or pod (k8s)." >&2
    echo "Bring the stack up first with 'make up' or 'make k8s-up'." >&2
    exit 1
  fi
fi

case "$RUNTIME" in
  docker) PSQL=(docker exec -i postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB") ;;
  k8s)    PSQL=(kubectl -n app exec -i deploy/postgres -- psql -U "$POSTGRES_USER" -d "$POSTGRES_DB") ;;
  *)      echo "ERROR: unknown RUNTIME='$RUNTIME' (expected docker|k8s)" >&2; exit 1 ;;
esac

echo "→ initialising schema + seed data via $RUNTIME"

# ----- schema + seed --------------------------------------------------------

"${PSQL[@]}" <<'SQL'
-- Tables --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id   TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id    TEXT PRIMARY KEY,
    name  TEXT NOT NULL,
    price NUMERIC(10, 2) NOT NULL DEFAULT 0
);
-- For installs created against the old schema (id+name only), add the column.
ALTER TABLE products ADD COLUMN IF NOT EXISTS price NUMERIC(10, 2) NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS orders (
    id      TEXT PRIMARY KEY,
    user_id TEXT,
    status  TEXT
);

CREATE TABLE IF NOT EXISTS payments (
    id       TEXT PRIMARY KEY,
    order_id TEXT,
    status   TEXT
);

CREATE TABLE IF NOT EXISTS allocation_decisions (
    id                UUID PRIMARY KEY,
    timestamp         TIMESTAMPTZ NOT NULL,
    snapshot          JSONB NOT NULL,
    plan              JSONB NOT NULL,
    degradation_level SMALLINT,
    executed          BOOLEAN DEFAULT FALSE,
    outcome           VARCHAR(50)
);

-- Seed data -----------------------------------------------------------------
-- ON CONFLICT DO NOTHING makes this script idempotent — safe to re-run.

INSERT INTO users (id, name) VALUES
    ('1', 'Alice Johnson'),
    ('2', 'Bob Martinez'),
    ('3', 'Carol Singh'),
    ('4', 'Dmitri Volkov'),
    ('5', 'Elena Park')
ON CONFLICT (id) DO NOTHING;

INSERT INTO products (id, name, price) VALUES
    ('p-1', 'Widget',           9.99),
    ('p-2', 'Gadget',          14.99),
    ('p-3', 'Sprocket',        19.50),
    ('p-4', 'Thingamajig',     24.00),
    ('p-5', 'Doohickey',        4.49),
    ('p-6', 'Premium Widget',  49.99),
    ('p-7', 'Mega Gadget',     79.95),
    ('p-8', 'Spare Part Kit',  12.75)
ON CONFLICT (id) DO NOTHING;

INSERT INTO orders (id, user_id, status) VALUES
    ('o-1001', '1', 'placed'),
    ('o-1002', '2', 'placed'),
    ('o-1003', '3', 'fulfilled'),
    ('o-1004', '1', 'cancelled')
ON CONFLICT (id) DO NOTHING;

INSERT INTO payments (id, order_id, status) VALUES
    ('pay-9001', 'o-1001', 'authorized'),
    ('pay-9002', 'o-1002', 'declined'),
    ('pay-9003', 'o-1003', 'authorized'),
    ('pay-9004', 'o-1004', 'pending')
ON CONFLICT (id) DO NOTHING;

-- Sanity output -------------------------------------------------------------
SELECT 'users'    AS table, COUNT(*) FROM users
UNION ALL
SELECT 'products' AS table, COUNT(*) FROM products
UNION ALL
SELECT 'orders'   AS table, COUNT(*) FROM orders
UNION ALL
SELECT 'payments' AS table, COUNT(*) FROM payments;
SQL

echo "✓ DB initialised."
