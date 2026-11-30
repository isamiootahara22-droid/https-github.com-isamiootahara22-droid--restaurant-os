# Restaurant OS v3.3.0 — Supplier Credit Notes & Payables Adjustments

## Delivered
- Added `supplier_credit_notes` and `supplier_payable_entries` with Alembic migration `0013_supplier_credit_notes`.
- A successful supplier goods return now creates one pending credit note in the same database transaction as the inventory return and negative stock-ledger movement.
- Credit-note value is calculated from returned quantity × original goods-receipt unit cost and rounded to the currency minor unit. Current configured default is EGP.
- Credit notes are tenant/branch/supplier scoped and uniquely linked to their source supplier return.
- Added manager/admin approval endpoint. Approval is idempotent and posts one negative payable adjustment entry; a rejected note cannot be approved.
- Added API endpoints to list credit notes and supplier payable adjustments.
- Unified Returns & Reconciliation UI now loads pending/approved credit notes, exposes manager/admin approval, and displays posted payable adjustments.
- Audit middleware records authenticated approval writes.

## API
- `GET /api/v1/supplier-credit-notes?tenant_id=1&branch_id=1`
- `POST /api/v1/supplier-credit-notes/{id}/approve`
- `GET /api/v1/supplier-payables?tenant_id=1&branch_id=1&supplier_id=1`

Credit-note approval requires an authenticated `MANAGER` or `ADMIN`. Inventory return creation remains available to roles with purchasing write permission under the role matrix.

## Accounting boundary
This is a supplier credit-note and credit-adjustment subledger, not a complete accounts-payable module. It does not yet include supplier invoices, opening payable balances, invoice matching, payment runs, remittances, allocations, AP aging, tax treatment, multi-currency exchange, or external accounting/ERP synchronization. Approved credit notes create a negative payable adjustment (reduce amount owed); no supplier cash payment is initiated. The default currency is EGP and must be aligned with the tenant's actual accounting currency before production use.

Provider settlement reconciliation remains a sample simulator.

## Verification
- Backend tests: 25 passed.
- Python bytecode compile: passed.
- Frontend production build: not verified because React dependencies are not available in this environment.
- Full Alembic chain could not be smoke-tested on SQLite because pre-existing migration `0011_transaction_controls` uses `ALTER`-style unique constraint creation unsupported by SQLite. Migration `0013` is intended for the configured PostgreSQL deployment.
