# Restaurant OS v3.5.0 — Supplier Payment Approval & Credit Allocation

## Included
- Supplier payment records are created in `PENDING` state and do not reduce invoice outstanding until an authorized Manager/Admin approves them.
- Approval posts one AP allocation and one negative supplier payable ledger entry atomically. Repeated approval is safe and returns the already-approved state.
- Pending payments can be rejected with a mandatory reason; rejected payments never reduce invoice balances.
- Payment list endpoint supports tenant/branch scope and optional status filtering.
- Unified frontend now displays the pending payment approval queue and provides a credit-note-to-invoice allocation editor for approved notes.
- Migration `0015_supplier_payment_approval` adds invoice linkage, payment status, approval metadata and rejection reason. Existing historical payments are marked APPROVED to preserve their already-posted allocations.

## API additions / behavior
- `GET /api/v1/supplier-payments?tenant_id=&branch_id=&status=`
- `POST /api/v1/supplier-payments/{payment_id}/approve`
- `POST /api/v1/supplier-payments/{payment_id}/reject` with `{"reason":"..."}`
- Existing `POST /api/v1/supplier-payments` now records a pending payment. Approval is a separate action.
- Existing `POST /api/v1/supplier-credit-notes/{id}/allocate` is now exposed in the unified AP interface.

## Controls and limitations
- Manager/Admin approval and tenant/branch checks are enforced server-side by middleware and route checks.
- This records an internal supplier payment and approval; it does not send a bank transfer or confirm bank settlement.
- Statement import and line-by-line supplier statement reconciliation are not implemented in this release.
- No frontend production build or browser E2E claim is made unless the React dependencies are installed and the build is run in a suitable environment.

## Upgrade
Apply Alembic migration `0015_supplier_payment_approval` after `0014_accounts_payable`. Historical payment rows are backfilled as `APPROVED` because v3.4 had already created their AP allocations and ledger entries.
