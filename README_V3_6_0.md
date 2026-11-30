# Restaurant OS v3.6.0 — Supplier Statement Reconciliation

## Supplier module coverage
This release consolidates the supplier lifecycle already present in the source:
- Supplier directory and purchase orders / goods receipts.
- Partial supplier returns with stock-ledger posting and idempotency.
- Pending supplier credit notes with Manager/Admin approval and payable adjustment.
- Supplier invoices, receipt-value matching, payment recording and approval, credit allocation, and AP aging.
- Supplier statement import and matching against the supplier payable subledger.

## v3.6.0 additions
- Added tenant-scoped supplier directory listing, Manager/Admin supplier activation control, and a branch-scoped supplier summary endpoint.
- Migration `0016_supplier_statements` creates statement headers and immutable imported statement-line records.
- `GET /api/v1/suppliers?tenant_id=` lists supplier master records; `PATCH /api/v1/suppliers/{id}` updates name, code, or active state; `GET /api/v1/suppliers/{id}/summary` provides branch-level supplier activity and AP balances by currency.
- `POST /api/v1/supplier-statements` imports a statement with reference, date, opening/closing balances, currency, and 1–1000 lines.
- `GET /api/v1/supplier-statements` lists statements and line-level matching results.
- `POST /api/v1/supplier-statements/{id}/reconcile` matches supplier references to invoice numbers, approved payment references, and approved credit-note numbers.
- Exact signed amount matches link to the corresponding payable ledger entry. Unknown references remain UNMATCHED; amount differences are VARIANCE.
- Statement closing-balance arithmetic is checked and included in the reconciliation status. Reconciliation does not create or mutate payable entries.
- Unified Returns & Reconciliation screen includes authenticated statement import and reconciliation controls.

## Statement line format
Each imported line has `external_reference`, `transaction_date`, and signed `amount`; `description` and `line_number` are optional. In the internal AP ledger convention, invoices are positive and approved payments / approved credit notes are negative. `closing_balance` should equal `opening_balance + sum(line amounts)`.

Example:
```json
{
  "tenant_id": 1,
  "branch_id": 1,
  "supplier_id": 12,
  "statement_reference": "SUP-STMT-2026-11",
  "statement_date": "2026-11-23",
  "opening_balance": "0.00",
  "closing_balance": "1000.00",
  "currency": "EGP",
  "lines": [
    {"external_reference":"INV-100", "transaction_date":"2026-11-01", "amount":"1000.00", "description":"Invoice"}
  ]
}
```

## Boundaries and remaining integrations
- Import accepts structured JSON. CSV/XLSX parsing and supplier-specific column mapping are not included.
- Matching is exact-reference and exact-signed-amount; fuzzy matching, statement-format profiles, and manual match/override workflows are not included.
- Currency conversion, tax/VAT compliance, bank transfer execution, bank statement matching, and accounting/ERP sync are not included.
- The separate payment-provider settlement simulator remains simulation-only.
- Supplier master data currently covers name, code and active state; richer contacts, tax IDs, payment terms, bank details and document storage remain future scope.

## Migration and operation
Apply Alembic migration `0016_supplier_statements` after `0015_supplier_payment_approval`. Endpoints require authenticated purchasing permissions; statement import and reconciliation additionally require Manager/Admin role policy. Tenant and branch scope is enforced.
