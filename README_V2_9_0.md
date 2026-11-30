# Restaurant OS v2.9.0 — Live Orders

This release adds a real-backend order workspace inside the existing React app. Select **Live Orders** in the navigation, enter API URL, tenant/branch IDs, and staff credentials, then log in and load products/orders. Create a cart and capture payment. The access/refresh tokens stay in memory and logout calls the server revocation endpoint.

## Run
- Backend: follow `README.md`, configure secrets/database, then run the FastAPI service.
- Frontend: `cd frontend && npm install && npm run dev`.
- Default local API URL: `http://localhost:8000`.

## Verification
Backend tests are run with `pytest`. Frontend compilation requires installing the package dependencies. This source archive does not include `node_modules`.
