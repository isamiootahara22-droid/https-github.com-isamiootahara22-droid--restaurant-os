# P0 Audit Status — v0.13-dev

## Concrete changes
- Added `reverse_posting()` to create append-only reversals for purchase receipts and POS recipe postings.
- Reversal entries point to original ledger entries using `reversal_of`; migration enforces a unique reversal reference.
- Receipt reversal blocks when stock has been consumed below the reversible quantity.
- Reversing a sale restores inventory at the original issue cost and recomputes weighted average cost.
- Fixed PostgreSQL idempotency race test synchronization: both workers rendezvous before INSERT, avoiding the prior barrier-after-insert deadlock possibility.

## Still not verified / blockers
- Original Restaurant OS full application source is not available in this workspace. No API integration, authentication/authorization, tenant/branch isolation, source document locks, or endpoint audit has been completed.
- PostgreSQL tests require a disposable database via `TEST_DATABASE_URL`; none is configured here, so database constraints, migration compatibility, concurrency race, and reversal SQL are not runtime-verified.
- Migration updates are standalone and may need a versioned upgrade migration for an existing deployment (the SQL is an integration-core schema script, not a production migration runner).
- Unit conversion, recipe version snapshots, source-document foreign keys, tenant RLS, app-role permission hardening, transfer/waste/adjustment/return workflows, and reconciliation remain open.
- Do not close P0 or start KDS/Refunds until integrated source exists and PostgreSQL + full application tests pass.
