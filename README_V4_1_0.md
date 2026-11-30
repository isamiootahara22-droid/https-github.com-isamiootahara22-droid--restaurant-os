# Restaurant OS v4.1.0-dev — Cross-Branch Inventory Dispatch & Receipt

## Included
- Two-party transfer document spanning two active branches and their respective warehouses within the same tenant.
- Draft creation does not change stock. Source dispatch deducts stock and records a signed stock-ledger movement; the transfer enters `IN_TRANSIT`.
- Destination branch records actual receipt quantities. Partial receipts are supported and each receipt has its own idempotency key and request hash.
- Receipt quantities cannot exceed the outstanding dispatched quantity. Replayed receipts do not double-post; reuse of a receipt key with a changed payload is rejected.
- Final receipt can close the transfer as `RECEIVED` or `RECEIVED_WITH_VARIANCE`; short quantities are explicitly stored per ingredient rather than silently added to destination stock.
- Weighted-average destination cost uses the source cost snapshot at dispatch. Source and destination movements are separate ledger rows and carry the transfer reference.
- Source branch inventory users can dispatch; destination branch inventory users can receive. Tenant/branch resource scope and audit middleware apply.
- Unified React Inventory Control screen now includes cross-branch transfer creation, dispatch, receipt, and transfer status visibility.

## API
- `GET /api/v1/inventory/inter-branch-transfers?tenant_id=&branch_id=` — transfers where the selected branch is source or destination.
- `POST /api/v1/inventory/inter-branch-transfers` — create draft using `tenant_id`, `source_branch_id`, `destination_branch_id`, `source_warehouse_id`, `destination_warehouse_id`, `reason`, `idempotency_key`, and `lines` (`ingredient_id`, `quantity`, optional `unit`).
- `POST /api/v1/inventory/inter-branch-transfers/{id}/dispatch` — source-branch dispatch.
- `POST /api/v1/inventory/inter-branch-transfers/{id}/receive` — destination-branch receipt using `idempotency_key`, `lines` (`ingredient_id`, `quantity_received`), and optional `final_receipt` boolean.

## Status lifecycle
- `DRAFT` → `IN_TRANSIT` → `PARTIALLY_RECEIVED` → `RECEIVED`
- A final receipt with shortages closes as `RECEIVED_WITH_VARIANCE` and stores `short_quantity` on affected lines.

## Verification
- Backend API tests: 45 passed.
- Python compilation: passed.
- SQLAlchemy metadata creation and API workflows exercised on SQLite test database.
- PostgreSQL migration execution, row-lock concurrency under PostgreSQL, full frontend dependency install/build, and live multi-branch authentication with real staff accounts remain to be verified in a deployment environment.

## Explicit limitations
- This is an internal branch-to-branch workflow, not a carrier/route/driver tracking system.
- Inventory quantities remain in ingredient base units; no unverified pack/density conversions are applied.
- UI uses IDs and a single ingredient line for a quick operational path; searchable branch/warehouse/ingredient selectors and multi-line receipt UI remain future UX work. API supports multiple lines.
- Accounting journal integration for goods in transit and shortage/overage valuation is not included.
- Barcode scanning and offline dispatch/receipt are not included.

## Operational test notes
- The interactive source UI connects to the configured API after staff login; no branch permission is granted by the UI itself.
- A final receipt records any shortage on the transfer record. It does not automatically create a supplier claim, write-off approval, or accounting journal; those require separate governed workflows.
