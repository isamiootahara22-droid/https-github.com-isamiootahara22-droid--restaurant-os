# Restaurant OS v3.7.0 — Complete Supplier Master Data

## Supplier master data delivered
- Legal/trading name and unique tenant supplier code
- Primary contact name, accounts email, phone and website
- Billing and delivery addresses
- Tax country code, unique tenant tax-registration number and commercial registration number
- Payment terms (0–365 days), default currency and preferred payment method
- Supplier credit limit, lead time in days and internal notes
- Protected bank instructions: bank name, account name, account number, IBAN and SWIFT/BIC

## Security for bank instructions
Bank details are encrypted before persistence with Fernet. Configure `SUPPLIER_BANK_ENCRYPTION_KEY` as a stable Fernet key in the deployment secret store. If it is not set, the application derives a separate encryption key from `AUTH_SECRET` (minimum 32 characters). The API never returns full account numbers, IBANs or SWIFT/BIC values; it returns bank name and last four digits only. The UI uses password inputs for bank identifiers.

Back up the encryption key securely. Changing either the dedicated key or the fallback `AUTH_SECRET` without a re-encryption procedure makes existing bank instructions unreadable. No plaintext bank details should be put into logs or support tickets.

Bank instructions are stored only; this release does not initiate transfers or verify beneficiary ownership.

## Accounts-payable defaults
- If invoice `due_date` is omitted, it is calculated from `invoice_date + supplier.payment_terms_days`.
- If invoice `currency` is omitted, supplier `default_currency` is used.
- Invoice responses include the supplier's preferred payment method for the payment-entry UI.
- Existing supplier records migrate with defaults: EG tax country, 30-day terms, EGP, bank transfer, zero credit limit and zero lead time.

## API changes
- `POST /api/v1/suppliers` creates the full supplier profile.
- `GET /api/v1/suppliers?tenant_id=...&search=...` searches name, code, email and tax registration number.
- `PATCH /api/v1/suppliers/{supplier_id}` updates profile, terms, status and encrypted bank instructions.
- `GET /api/v1/suppliers/{supplier_id}/summary` now includes the complete masked profile.
- Supplier invoice creation accepts optional `due_date` and `currency`, applying supplier defaults when omitted.

Supplier profile writes and bank detail changes require Manager/Admin application authorization. The global auth middleware additionally enforces purchasing permissions and tenant scope.

## Migration
Alembic head: `0017_supplier_master_data` (down revision `0016_supplier_statements`). Existing supplier rows receive safe defaults; bank fields remain empty.

## Verification
- Backend pytest: 35 passed.
- Python compileall: passed.
- Alembic graph: 0017 is head.
- Frontend TSX syntax/type check using temporary ambient React declarations: passed.
- Full Vite production build: not verified because React/Vite dependencies are not installed in this environment.
- PostgreSQL migration execution: not run here; run `alembic upgrade head` against a backed-up PostgreSQL database before deployment.

## Remaining supplier boundaries
- Supplier bank data is not used to send payments. Payment approvals remain internal ledger controls.
- Supplier document uploads (tax certificates, commercial registration, contracts) and multi-contact records are not yet implemented.
- Credit limit is stored as supplier master data but is not yet an enforced purchasing exposure limit.
- CSV/XLSX statement import and manual/fuzzy statement matching remain future work.
