# P0 Audit status — v0.14-dev

## Added in this draft
- Decimal-only conversions among mass (g/kg/mg), volume (ml/l/cl), and count (pcs/piece/unit/dozen). Cross-dimensional conversions are rejected.
- `post_waste`: negative ledger movements at locked average cost; positive input quantities only; no stock-negative.
- `post_reconciliation`: count delta is computed from captured system quantity; under balance lock, captured system quantity is compared with current quantity to reject stale count submissions.
- Migration 003 expands posting document source types for WASTE and STOCK_COUNT.

## Validation status
- Pure helper tests cover conversions, incompatible units, reconciliation delta, invalid waste, and negative counts.
- SQL posting functions are not executed against PostgreSQL because no TEST_DATABASE_URL is available.
- No API/auth/tenant/branch integration, no real source document locks, no FK/RLS, no production migration validation.
- Important integration requirement: all quantities must be converted to ingredient's canonical balance unit before posting. Count workflow should snapshot system quantities at count start and reject/refresh stale lines. For multi-line count, lock balances in ingredient ID order and post all lines atomically.

## Gate
Do not close P0 or call this production ready. Do not start KDS/refunds. The original app source is still not available in this workspace.
