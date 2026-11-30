"""PostgreSQL acceptance tests; skipped unless TEST_DATABASE_URL is set.

Only run against a disposable test database. These tests exercise real unique
constraints and independent PostgreSQL connections, not a mocked engine.
"""
import os
from pathlib import Path
from threading import Barrier
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

DSN = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_DATABASE_URL not configured; requires disposable PostgreSQL")
MIGRATION = Path(__file__).parents[1] / "sql" / "001_inventory_integrity.sql"


def _engine_and_migrate():
    engine = create_engine(DSN, pool_size=4, max_overflow=0)
    # Run the supplied migration on the explicitly configured test database.
    with engine.raw_connection() as raw:
        cursor = raw.cursor()
        cursor.execute(MIGRATION.read_text(encoding="utf-8"))
        raw.commit()
        cursor.close()
    return engine


def test_postgres_advisory_lock_serializes_same_source():
    engine = _engine_and_migrate()
    try:
        with engine.connect() as c1, engine.connect() as c2:
            t1 = c1.begin(); t2 = c2.begin()
            c1.execute(text("SELECT pg_advisory_xact_lock(hashtext('test-source-lock'))"))
            result = c2.execute(text("SELECT pg_try_advisory_xact_lock(hashtext('test-source-lock'))")).scalar()
            assert result is False
            t1.rollback(); t2.rollback()
    finally:
        engine.dispose()


def test_postgres_constraints_migration_is_installed():
    engine = _engine_and_migrate()
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT to_regclass('inventory_ledger_entries') IS NOT NULL")).scalar()
            assert conn.execute(text("SELECT to_regclass('inventory_stock_balances') IS NOT NULL")).scalar()
            assert conn.execute(text("SELECT to_regclass('inventory_postings') IS NOT NULL")).scalar()
    finally:
        engine.dispose()


def test_concurrent_same_idempotency_key_allows_only_one_posting():
    engine = _engine_and_migrate()
    tenant = str(uuid4())
    source_ids = [str(uuid4()), str(uuid4())]
    key = "pg-race-" + str(uuid4())
    barrier = Barrier(2)

    def attempt(source_id):
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                conn.execute(text("""INSERT INTO inventory_postings
                    (tenant_id,source_type,source_id,idempotency_key,request_hash,result_json,posted_by)
                    VALUES (:tenant,'POS_ORDER',:source,:key,'test-hash','{}'::jsonb,:actor)"""),
                    {"tenant": tenant, "source": source_id, "key": key, "actor": str(uuid4())})
                barrier.wait(timeout=10)
                tx.commit()
                return "committed"
            except IntegrityError:
                tx.rollback()
                return "conflict"
            except Exception:
                tx.rollback()
                raise

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, source_ids))
        assert sorted(results) == ["committed", "conflict"]
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM inventory_postings WHERE tenant_id=:t AND idempotency_key=:k"), {"t":tenant,"k":key})
        engine.dispose()


## v0.12-dev audit update
- Added a real two-connection PostgreSQL unique-key race test for idempotency posting records.
- Tests apply the migration to the configured test database before checking schema.
- Added `P0_AUDIT_STATUS_v0.12.md`; original application repository is still missing, and integration/reversal/FK/RLS work remains blocked.

## v0.13-dev — reversal engine draft
- Adds `reverse_posting()` for posted purchase receipts and POS recipe deductions.
- Reversal creates new append-only ledger entries and links each line through `reversal_of`; original rows remain untouched.
- Schema allows `REVERSAL` posting records and enforces a unique reversal reference per ledger row.
- Receipt reversals fail if available stock is below the quantity being reversed.
- Cost treatment is explicitly current-average removal for receipt reversal and original issue cost for sale reversal; this is not a full historical re-costing engine.
- Reversal requires the caller to lock the source document and execute in one DB transaction. PostgreSQL behavior remains unverified without `TEST_DATABASE_URL`.
- `sql/002_inventory_reversal_upgrade.sql` is a separate upgrade script for an existing v0.11/v0.12 core schema; apply it through your migration process.

## v0.14-dev — Stock control draft
- Adds unit conversion for mass, volume, and count units only; no density or package assumptions.
- Adds waste posting as negative append-only ledger movements, at the locked balance's current average cost.
- Adds stock-count reconciliation using counted quantity minus captured system quantity; rejects stale captured system balances after row locking.
- Adds SQL upgrade `003_stock_control_upgrade.sql` to permit `WASTE` and `STOCK_COUNT` posting source types.
- Caller must still enforce access scope, source-document lock, transaction, and use the canonical ingredient unit; migration and PostgreSQL tests remain unverified here.
