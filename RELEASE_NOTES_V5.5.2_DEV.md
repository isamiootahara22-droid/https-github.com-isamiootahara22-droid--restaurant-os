# Restaurant OS v5.5.2-dev

Development increment based on the available `v5.2.0-unified-master` source archive.

## Included
- Transaction-local RLS context is reapplied after SQLAlchemy transaction boundaries.
- Staff self-service RLS write policy correction (`0026_staff_self_write`).
- Refresh-token lookup narrowed to tenant + user context; token hash remains authoritative.
- PostgreSQL-backed API tests for tenant and branch request authorization.
- CI PostgreSQL runtime-role provisioning retained for execution in GitHub Actions.

## Verification
- Python compile check: passed.
- Local test suite: **64 passed, 6 skipped**.
- Alembic migration head: `0026_staff_self_write`.
- CI YAML parse: passed.
- PostgreSQL 16: not executed; no local server or test DSNs were available.
- GitHub Actions: not triggered; no connected remote/run result was available.

Skipped tests are not evidence of PostgreSQL success. Operational-table and child-table RLS coverage remains incomplete. Production approval is withheld.
