# Restaurant OS v3.2.0 — Supplier Returns API

## Delivered
- Added `supplier_returns` and `supplier_return_lines` with migration `0012_supplier_returns`.
- Added authenticated `POST /api/v1/goods-receipts/{receipt_id}/returns` with mandatory reason and `Idempotency-Key`.
- Added `GET /api/v1/goods-receipts` to inspect real receipt lines and remaining returnable quantities, and `GET /api/v1/supplier-returns` for posted return history.
- Validates receipt/branch/tenant ownership, line membership, positive quantities, duplicate lines, cumulative returned quantity, and available stock.
- Uses row locks on receipt and receipt-line records for PostgreSQL concurrency safety. A return cannot exceed the original receipt-line quantity or current on-hand balance.
- Decreases the same `stock_balances` used by goods receiving and appends a negative `SUPPLIER_RETURN` row to `stock_ledger`. The original receipt and ledger rows are not edited.
- Adds a live API workflow in the unified Returns & Reconciliation screen. The settlement panel remains a clearly labeled local simulator.

## API contract
`POST /api/v1/goods-receipts/{receipt_id}/returns`

Header: `Idempotency-Key: <unique-key>`

Body:
```json
{
  "tenant_id": 1,
  "branch_id": 1,
  "reason": "Damaged packaging",
  "lines": [{"goods_receipt_line_id": 42, "quantity": "2.5"}]
}
```

Required role permission: purchasing write (ADMIN, MANAGER, or INVENTORY under the current role matrix). All operations remain tenant and branch scoped.

## Accounting and integration boundaries
- Stock valuation is reduced at the current weighted-average cost; the supplier return document retains the original receipt unit cost for supplier-side valuation reference.
- This milestone does not create supplier credit/debit notes, alter accounts payable, initiate supplier payouts, or connect to external ERP/accounting systems.
- PostgreSQL row locking is required for production concurrent-write guarantees. SQLite test mode does not provide equivalent row-level locking.
- Provider settlement reconciliation is still simulation-only.

## Verification
- Backend test suite: 24 passed.
- Python compile check: passed.
- Frontend production build: not verified in this environment because React dependencies were previously unavailable; do not treat the UI as browser-tested.
