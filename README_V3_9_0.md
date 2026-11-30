# Restaurant OS v3.9.0 — Supplier Governance & Payment Safeguards

## Purpose
This release completes the staff-managed supplier master-data governance layer. Supplier-submitted values remain separate from operational master data until an authorized Manager/Admin explicitly applies an approved submission. Missing supplier-provided data is not fabricated from defaults.

## Delivered
- Multi-contact supplier directory with primary contact designation.
- Compliance document metadata register with issue/expiry dates, pending review, verified/rejected states, reviewer identity and expiry status (valid, expiring, expired).
- Explicit application of approved supplier submissions to a limited allowlist of supplier master fields: contact details, tax registration, commercial registration, payment terms and delivery lead time.
- Applied submission metadata (`applied_at`, `applied_by_user_id`, `applied_fields`) and protection against applying the same submission twice.
- Completion queue now keeps approved-but-not-applied submissions visible; it tracks unconfirmed payment terms and delivery lead time, unverified bank instructions, and pending/rejected/expired/expiring compliance documents.
- Owner-confirmation flags distinguish system defaults (e.g. 30-day terms or zero-day lead time) from values deliberately entered by an authorized owner.
- Independent bank verification state, verifier identity and timestamp. Editing or clearing bank instructions automatically revokes verification.
- Bank-transfer payment approval is blocked unless encrypted bank instructions are configured and independently verified by a Manager/Admin.
- Sensitive bank/password keys are rejected recursively in supplier submissions, including nested and case-variant keys.
- New endpoints are tenant scoped and protected by purchasing permission policy.
- Existing React supplier operations screen now includes contacts, document register/review, explicit apply-to-master action and bank verification controls.

## New API
- `POST /api/v1/suppliers/{supplier_id}/submissions/{submission_id}/apply`
- `POST /api/v1/suppliers/{supplier_id}/bank-verification`
- `GET /api/v1/suppliers/{supplier_id}/contacts`
- `POST /api/v1/suppliers/{supplier_id}/contacts`
- `PATCH /api/v1/suppliers/{supplier_id}/contacts/{contact_id}` (edit, mark primary, or deactivate)
- `POST /api/v1/suppliers/{supplier_id}/documents`
- `GET /api/v1/supplier-documents`
- `POST /api/v1/supplier-documents/{document_id}/review`

## Data and security boundaries
- The document register stores metadata only. It does not upload, store, virus-scan, or serve document binaries. A private object-storage integration and malware scanning remain required before accepting actual files.
- Supplier intake remains staff-assisted; a separate authenticated supplier portal/invitation flow is not included.
- Bank verification records an authorized person's independent verification attestation and method/reference; it does not contact a bank or validate account ownership through a banking network.
- Supplier payment records remain internal AP allocations; no bank transfer is initiated.
- Approved submission application is a separate, explicit manager/admin action and is not an automatic side effect of approval.

## Migration
Alembic head: `0019_supplier_governance` (down revision `0018_supplier_data_review`).

## Verification
- Backend tests: 39 passed.
- Python compileall: passed.
- Alembic graph: one head, `0019_supplier_governance`.
- PostgreSQL migration execution was not run because no PostgreSQL service/driver is available in this environment. SQLite migration testing is blocked by an earlier migration (`0011_transaction_controls`) that uses ALTER constraints unsupported by SQLite.
- Frontend production build was not run: npm dependency installation could not complete because package-registry access was unavailable. Frontend source was updated but requires a full build in the project environment.
