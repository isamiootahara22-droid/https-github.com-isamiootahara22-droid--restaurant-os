# Restaurant OS v5.2.0-dev — Unified Master Release

This package is built from the uploaded v4.3.0 source and consolidates all functionality verifiably present in that source, plus the v5.2.0 financial audit ledger increment.

Included baseline modules:
- POS, orders, payments, cash management and shifts
- Authentication, MFA foundations, role permissions, tenant/branch authorization and request audit
- Supplier purchasing, receiving, returns, credit notes, AP, statements, supplier data review and governance
- Inventory controls and inter-branch transfers
- Recipe/BOM versioning and ingredient unit conversions
- Kitchen Display System

Added in v5.2.0-dev:
- Append-only tenant-scoped financial audit ledger with SHA-256 hash chaining
- SQLite/PostgreSQL mutation-rejection triggers in migration 0024
- Invoice creation and supplier payment lifecycle event capture in the same DB transaction
- Financial audit API and live React screen
- Supplier payment maker-checker hardening

Important scope boundary:
The later v4.4-v5.1.14 source archives were not available in this workspace. Therefore this package does not claim to include all features previously described in those unavailable builds. Delivery, reservations, catering, marketing automation, complete general ledger, supplier scorecards, three-way invoice line matching, variance cases, OCR and quality/reliability modules remain to be reconciled or implemented. See docs/UNIFIED_RELEASE_SCOPE.md.

Verification:
- Backend tests: 53 passed
- Python compile: passed
- TSX syntax diagnostics: 0
- ZIP integrity is checked on the generated release archive
- PostgreSQL migration and full frontend production build are not verified in this environment
