# Restaurant OS v3.8.0 — Supplier Data Intake & Owner Verification

## Purpose
This release introduces a controlled workflow for information reported by suppliers. Missing values are not invented or silently completed. Supplier-reported information remains a submission until an authorized Manager/Admin reviews it.

## Delivered
- Versioned supplier submissions by category: contacts, tax identity, commercial registration, bank-detail metadata, payment-term proposals, delivery lead time, compliance-document metadata and other.
- Tenant-scoped submission intake and review queue.
- Submission provenance: source, submitting user/role, version and timestamp.
- Owner decision: approve or reject, with reviewer identity, review timestamp and review note.
- Rejection requires a reason.
- Only pending submissions can be reviewed.
- New submissions create a new version; previous versions remain available.
- Supplier completion queue reports missing or awaiting-review profile items without fabricating values.
- Explicit safety rule: approval does not automatically overwrite supplier master data.
- General-purpose submission JSON rejects raw account number, IBAN, SWIFT/BIC, password and routing-number fields. Use the existing encrypted bank-instructions workflow for banking values.

## API
- `POST /api/v1/suppliers/{supplier_id}/submissions`
  - Body: `tenant_id`, `category`, `submitted_data`.
  - Creates a PENDING version.
- `GET /api/v1/supplier-data-submissions?tenant_id=...&supplier_id=...&status=...`
  - Lists versioned submissions.
- `POST /api/v1/supplier-data-submissions/{submission_id}/review`
  - Body: `decision` (`APPROVE` or `REJECT`) and optional `note`.
  - Manager/Admin only; rejection requires a note.
  - Response explicitly reports `applied_to_supplier_master: false`.
- `GET /api/v1/supplier-completion-queue?tenant_id=...`
  - Lists supplier profile completion tasks and their status.

## Data integrity and boundaries
- `PENDING`, `APPROVED`, and `REJECTED` are distinct states.
- Approval means the submitted evidence/data was reviewed; it does not mean the value has been copied into the operational supplier profile.
- An authorized owner must separately update the master record after verification.
- This release provides staff-assisted supplier-data intake. A separately authenticated supplier portal, secure document binary storage/scanning, multi-contact permissions, and verified-bank payment gating are not implemented yet.
- The bank metadata submission form must never contain raw banking credentials. The existing encrypted bank-instructions workflow remains the only supported storage path for bank identifiers.
- The completion queue is an owner worklist, not an automatic compliance certification.

## Migration
Alembic head: `0018_supplier_data_review` (down revision `0017_supplier_master_data`).

## Verification
- Backend tests: 35 passed.
- Python compileall: passed.
- Alembic graph: `0018_supplier_data_review` is head.
- Full frontend production build and PostgreSQL migration execution were not run in this environment.
