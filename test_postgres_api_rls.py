"""API-level tenant/branch authorization tests on a non-owner PostgreSQL role.

Requires a migrated disposable PostgreSQL database, TEST_DATABASE_URL for
fixture seeding, and RLS_TEST_DATABASE_URL for the application runtime role.
"""
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.main import app
import app.db as db_module
import app.main as main_module
from app.auth import _access
from app.models.core import StaffUser

ADMIN_DSN = os.getenv('TEST_DATABASE_URL')
RUNTIME_DSN = os.getenv('RLS_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(
    not (ADMIN_DSN and RUNTIME_DSN),
    reason='requires migrated PostgreSQL 16 admin and non-owner runtime DSNs',
)


def test_api_rejects_cross_tenant_and_cross_branch_requests(monkeypatch):
    admin = create_engine(ADMIN_DSN)
    runtime = create_engine(RUNTIME_DSN, pool_pre_ping=True)
    RuntimeSession = sessionmaker(bind=runtime, autoflush=False, autocommit=False, expire_on_commit=False)
    suffix = uuid4().hex[:12]
    tenant_id = branch_id = other_branch_id = user_id = None
    try:
        with admin.begin() as conn:
            tenant_id = conn.execute(text(
                "INSERT INTO tenants(name,slug,active,created_at) VALUES (:n,:s,true,now()) RETURNING id"
            ), {'n': 'API RLS ' + suffix, 's': 'api-rls-' + suffix}).scalar_one()
            branch_id = conn.execute(text(
                "INSERT INTO branches(tenant_id,name,code,active) VALUES (:t,'Assigned','A1',true) RETURNING id"
            ), {'t': tenant_id}).scalar_one()
            other_branch_id = conn.execute(text(
                "INSERT INTO branches(tenant_id,name,code,active) VALUES (:t,'Other','A2',true) RETURNING id"
            ), {'t': tenant_id}).scalar_one()
            user_id = conn.execute(text("""
                INSERT INTO staff_users(tenant_id,branch_id,email,full_name,password_hash,role,active,mfa_enabled,mfa_last_counter,created_at)
                VALUES (:t,:b,:e,'API RLS User','not-a-real-hash','MANAGER',true,false,-1,now()) RETURNING id
            """), {'t': tenant_id, 'b': branch_id, 'e': 'api-' + suffix + '@example.test'}).scalar_one()

        with admin.connect() as conn:
            user = conn.execute(text('SELECT id, tenant_id, branch_id, email, role FROM staff_users WHERE id=:id'), {'id': user_id}).mappings().one()
        monkeypatch.setenv('AUTH_ENFORCE', 'true')
        monkeypatch.setenv('AUTH_SECRET', os.getenv('AUTH_SECRET', 'test-auth-secret-that-is-at-least-32-bytes-long'))
        # _access consumes a StaffUser-shaped object; a simple namespace is enough.
        from types import SimpleNamespace
        token = _access(SimpleNamespace(id=user['id'], tenant_id=user['tenant_id'], branch_id=user['branch_id'], role=user['role']))
        monkeypatch.setattr(db_module, 'SessionLocal', RuntimeSession)
        monkeypatch.setattr(main_module, 'SessionLocal', RuntimeSession)
        headers = {'Authorization': 'Bearer ' + token}
        with TestClient(app) as client:
            # A valid authenticated request proves the FastAPI dependency receives
            # transaction-local context and can read the caller's RLS-protected row.
            me = client.get('/api/v1/auth/me', headers=headers)
            assert me.status_code == 200, me.text
            assert me.json()['user']['tenant_id'] == tenant_id

            cross_tenant = client.get(
                f'/api/v1/products?tenant_id={tenant_id + 999999}', headers=headers
            )
            assert cross_tenant.status_code == 403, cross_tenant.text

            cross_branch = client.get(
                f'/api/v1/inventory/balances?tenant_id={tenant_id}&branch_id={other_branch_id}',
                headers=headers,
            )
            assert cross_branch.status_code == 403, cross_branch.text

            same_branch = client.get(
                f'/api/v1/inventory/balances?tenant_id={tenant_id}&branch_id={branch_id}',
                headers=headers,
            )
            assert same_branch.status_code == 200, same_branch.text
    finally:
        with admin.begin() as conn:
            if tenant_id is not None:
                conn.execute(text('DELETE FROM tenants WHERE id=:id'), {'id': tenant_id})
        admin.dispose()
        runtime.dispose()
