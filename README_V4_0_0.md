# Restaurant OS v4.0.0-dev — Inventory Control

## Included
- Draft-first stock count, waste, controlled adjustment and inter-warehouse transfer documents.
- Count snapshots capture the system quantity; posting fails closed if the balance changed after the count was prepared.
- Transactional stock balance and ledger updates, with non-negative stock enforcement.
- Transfer-in and transfer-out ledger movements, preserving source weighted-average cost and calculating destination weighted-average cost.
- Manager/Admin controlled posting for stock counts, adjustments and reversals; Inventory role can prepare documents and post waste/transfers.
- Explicit reversal documents for posted non-reversal operations; no destructive edits to posted history.
- Tenant/branch scope, request idempotency, duplicate-line rejection and audit middleware integration.
- New authenticated Inventory Control tab in the unified React app, connected to the new API.

## API
- `GET /api/v1/inventory/operations?tenant_id=&branch_id=`
- `POST /api/v1/inventory/operations`
- `POST /api/v1/inventory/operations/{operation_id}/post`
- `POST /api/v1/inventory/operations/{operation_id}/reverse`

Create body shape:
- Common: `tenant_id`, `branch_id`, `warehouse_id`, `operation_type`, `reason`, `idempotency_key`, `lines`.
- `COUNT`: each line has `ingredient_id`, `counted_quantity`.
- `WASTE` / `TRANSFER`: each line has `ingredient_id`, `quantity`.
- `ADJUSTMENT`: each line has `ingredient_id`, signed `delta`.
- `TRANSFER` additionally requires `target_warehouse_id`.
- Quantities must use the ingredient's base unit; no density or packaging assumptions are made.

## Verification
- Backend API tests: 43 passed.
- Python compileall: passed.
- Full frontend dependency install/build and PostgreSQL migration/concurrency execution were not verified in this environment.

## Explicit limitations
- The UI takes warehouse and ingredient IDs directly; a later UX pass should add searchable selectors backed by API catalog data.
- No blind/background cycle-count scheduling, barcode scanning, offline sync, or multi-user count sessions yet.
- Transfers are within one branch only; cross-branch stock movements need an inter-branch dispatch/receipt protocol.
- Inventory value/accounting journals and external ERP synchronization are not included.
- Unit conversion remains restricted to explicit ingredient base units; density and pack-size conversions require maintained master data.
