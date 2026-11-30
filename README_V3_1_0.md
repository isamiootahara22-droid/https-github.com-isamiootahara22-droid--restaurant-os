# Restaurant OS v3.1.0 — Returns & Reconciliation Lab

This milestone extends the unified React application with a **Returns & Reconciliation** navigation area.

## Interactive test workflows

- Supplier goods-return exercise using a sample goods receipt, supplier, quantity cap, mandatory reason, and local activity log.
- Card-provider settlement exercise calculating an estimated percentage fee, expected net payout, and settlement variance; reconciliation runs are recorded in a local activity list.
- Existing Overview, POS, Cash Management, Integrated Ops, Live Orders, and Transaction Control areas remain in the same app.

## Scope and safety

The new Returns & Reconciliation Lab is explicitly a **local simulation**. It does not mutate backend stock balances, post inventory ledger reversals, issue supplier debit notes, communicate with a payment provider, or verify bank deposits. Its provider fee model is intentionally simple and excludes fixed fees, reserves, chargebacks, and other adjustments. Do not use its sample calculations as accounting records.

The previous v3.0 Transaction Control API remains the live API-connected refund/void module. No new backend endpoint or migration is introduced in this milestone.

## Verification

- Backend test suite: 34 passed, 3 skipped (PostgreSQL concurrency tests require `TEST_DATABASE_URL`).
- Backend Python compilation: passed.
- Frontend build: not verified; React and React DOM dependencies are absent in this environment, so `npm run build` cannot complete. Install dependencies in the frontend directory before building.
