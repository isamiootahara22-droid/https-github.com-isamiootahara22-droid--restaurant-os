# Restaurant OS v3.4.0 — Accounts Payable

## Included
- Supplier invoice register with unique supplier invoice numbers.
- Optional goods-receipt matching: supplier and branch must match and invoice gross must equal receipt valuation to within EGP 0.01.
- Supplier payments recorded against one invoice with overpayment prevention and unique payment references.
- Approved supplier credit-note allocation against an invoice, limited by both remaining credit and invoice balance.
- AP aging report with current, 1–30, 31–60, 61–90 and over-90-day buckets.
- Manager/Admin write controls and tenant/branch scoping through the existing auth middleware.
- React interface for invoice entry, payments, invoice register and aging summary.

## API
- `POST/GET /api/v1/supplier-invoices`
- `POST /api/v1/supplier-payments`
- `POST /api/v1/supplier-credit-notes/{id}/allocate`
- `GET /api/v1/supplier-ap/aging?tenant_id=...&branch_id=...&as_of=YYYY-MM-DD`

## Important limitations
- Supplier payments are records of payments made outside this application. No bank transfer, cheque clearing, card payment, or payment-provider action is initiated.
- Invoice-to-receipt matching is header-value matching, not a full multi-line tax/quantity/price variance workflow.
- Credit allocation is available through the API; the current UI exposes invoice creation, payment posting and aging, but not yet the credit-allocation editor.
- No tax/VAT handling, multi-currency FX, withholding tax, payment approval matrix, bank reconciliation, AP opening-balance import, or accounting-provider integration.
- Aging uses invoice due date and allocation totals; it is a practical operational report, not a statutory accounting statement.

## Upgrade
Apply Alembic migration `0014_accounts_payable` after `0013_supplier_credit_notes`. Existing supplier credit notes and payable adjustments are retained. No invoices or payments are fabricated/backfilled.

## Verification
Backend API suite: 39 passed, 3 PostgreSQL-only concurrency tests skipped without `TEST_DATABASE_URL`.
Python compile check passed. Frontend build was attempted but could not complete because React and its type packages are unavailable in this environment. ZIP integrity is checked at release packaging.
