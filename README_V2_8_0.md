# Restaurant OS v2.8.0 — Integrated Ops Workbench

This milestone adds the **Integrated Ops** tab to the existing React frontend. It is an interactive sandbox for testing a restaurant workflow across shift prerequisites, sale capture, recipe-based demo stock deduction, refund/void request validation, simulated approval roles, and a local event log.

### Run
```bash
cd frontend
npm install
npm run dev
```

### Test the interface
1. Open **Cash Management** and open a shift.
2. Select **Integrated Ops**.
3. Enter an order reference and run **Complete test sale**. Observe cash sales, orders, and demo stock balances.
4. Select Cashier and attempt a refund/void with a reason. It queues an approval event.
5. Switch to Manager or Owner and run the same request to simulate approval.
6. Review the event log.

**Sandbox warning:** This UI is not connected to the backend, the events are not durable, and the permissions are client-side only. The sale uses a fixed demo amount and recipe. No real payments, refunds, voids, or inventory transactions are made.
