# P0 Integrity Audit — v0.12-dev

## Scope reviewed
The only source available in this runtime is the standalone `restaurant_inventory_core` v0.11 draft. The original Restaurant OS/FastAPI repository is **not present**, so endpoint-by-endpoint isolation audit and actual integration cannot be performed in this run.

## Findings in the standalone core
- Ledger schema is append-only via trigger; app-role UPDATE/DELETE grants still must be denied at deployment.
- Receipt/order posting records have tenant/source uniqueness and tenant/idempotency-key uniqueness.
- Posting functions assume caller holds the source-document lock and wraps all work in one transaction; those locks are not implemented by this package.
- `inventory_stock_balances` enforces nonnegative quantity, but the source posting adapter must lock/revalidate and ensure errors roll back all affected rows.
- Reversal workflow is not implemented.
- Actual FKs to tenant, branch, warehouse, ingredient, source document and user are placeholders.
- Recipe version snapshotting and unit conversion are integration responsibilities and not yet implemented.
- The earlier PostgreSQL tests were a lock smoke test. This revision adds a real two-connection uniqueness race test, but it remains skipped without a configured disposable PostgreSQL DSN.

## Test status in this environment
- Unit validation tests: runnable.
- PostgreSQL migration/concurrency tests: skipped when `TEST_DATABASE_URL` is absent; no pass claim.
- Full API integration/security suite: blocked because the original application source is unavailable.

## Gate
Do not mark P0 closed or start KDS/Refunds until the core is integrated, source locks/transactions are implemented, reversals and FK/RLS/authorization are completed, and PostgreSQL concurrency + full regression suite pass.
