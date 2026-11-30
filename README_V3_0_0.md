# Restaurant OS v3.0.0 — Transaction Controls

This release extends the v2.9.0 source with manager-controlled transaction reversals.

## Run backend
1. Configure backend `.env` and database using `backend/.env.example` / project setup.
2. From `backend/`, install `requirements.txt`.
3. Run `alembic upgrade head`.
4. Start API: `uvicorn app.main:app --reload --port 8000`.

## Run frontend
From `frontend/`, install dependencies and run the Vite development server using the existing package scripts. Open **Transaction Control**, enter the API URL, tenant and branch, then sign in with a Manager/Admin account.

## API
- `POST /api/v1/orders/{id}/refunds` — body `{ "amount": "25.00", "reason": "..." }`, required `Idempotency-Key`.
- `POST /api/v1/orders/{id}/void` — body `{ "reason": "..." }`, required `Idempotency-Key`.
- `GET /api/v1/transactions/reversals?tenant_id=1&branch_id=1` — reversal event history.

Refunds and voids require a server-verified Manager/Admin role. Cashier UI access cannot bypass backend authorization. Refund records do not move funds through an external processor. Voiding an unpaid order restores its recipe deductions; paid-order refunds do not automatically restore stock.

See `docs/V3_0_TRANSACTION_CONTROLS.md` for scope and limitations.
