# Restaurant OS v4.3.0-dev — Kitchen Display System

Adds order-linked KDS tickets and per-item preparation workflow.

## Implemented
- POS order creation generates one kitchen ticket and ticket-item snapshots in the same database transaction.
- Order idempotency replay returns the prior order and does not duplicate its ticket.
- Item routing derives station from product category name, uppercased; uncategorized items route to `GENERAL`.
- API: `GET /api/v1/kitchen/tickets?tenant_id=...&branch_id=...&station=...`.
- API: `POST /api/v1/kitchen/tickets/{ticket_id}/items/{item_id}/status` with `{ "status": "PREPARING|READY|SERVED" }`.
- Enforced transition sequence: NEW → PREPARING → READY → SERVED. Invalid skips are 409.
- Tickets disappear from active-ticket list once all items are served.
- Unified React app adds Kitchen Display tab with API base URL, tenant/branch, token, station filter, refresh, and bump controls.
- Migration `0023_kitchen_display`.

## Not delivered
Configurable station map, websocket/push refresh, department printer integration, item modifiers/notes from POS, courses/hold-fire, void/recall, expo coordination, offline KDS, and PostgreSQL concurrency validation.

## Verification
Backend test suite and Python compile checks are run for this release. Full React production build and live PostgreSQL migration are environment-dependent and are not claimed unless completed.
