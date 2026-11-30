"""Real PostgreSQL tests for authentication-safe staff RLS. Requires a non-owner DSN."""
import os
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from app.db import set_rls_context

DSN = os.getenv('RLS_TEST_DATABASE_URL')
pytestmark = pytest.mark.skipif(not DSN, reason='RLS_TEST_DATABASE_URL requires PostgreSQL 16 and non-owner role')


def test_runtime_role_is_non_owner_and_cannot_bypass_rls():
    engine = create_engine(DSN)
    try:
        with engine.connect() as c:
            role = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")).one()
            assert role.rolsuper is False and role.rolbypassrls is False
            assert c.execute(text("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid='staff_users'::regclass")).scalar_one()
    finally:
        engine.dispose()


def test_staff_lookup_fails_closed_and_is_tenant_scoped():
    admin_dsn = os.getenv('TEST_DATABASE_URL')
    if not admin_dsn:
        pytest.skip('TEST_DATABASE_URL is required to seed disposable test records')
    admin, runtime = create_engine(admin_dsn), create_engine(DSN)
    from uuid import uuid4
    suffix = uuid4().hex[:12]
    try:
        with admin.begin() as c:
            tenant = c.execute(text("INSERT INTO tenants(name,slug,active,created_at) VALUES (:n,:s,true,now()) RETURNING id"), {'n':'RLS auth '+suffix,'s':'rlsauth'+suffix}).scalar_one()
            branch = c.execute(text("INSERT INTO branches(tenant_id,name,code,active) VALUES (:t,'Auth branch','AUTH',true) RETURNING id"), {'t':tenant}).scalar_one()
            user = c.execute(text("INSERT INTO staff_users(tenant_id,branch_id,email,full_name,password_hash,role,active,mfa_enabled,mfa_last_counter,created_at) VALUES (:t,:b,:e,'RLS User','not-a-real-hash','CASHIER',true,false,-1,now()) RETURNING id"), {'t':tenant,'b':branch,'e':'auth-'+suffix+'@example.test'}).scalar_one()
            other_user = c.execute(text("INSERT INTO staff_users(tenant_id,branch_id,email,full_name,password_hash,role,active,mfa_enabled,mfa_last_counter,created_at) VALUES (:t,:b,:e,'Other User','not-a-real-hash','CASHIER',true,false,-1,now()) RETURNING id"), {'t':tenant,'b':branch,'e':'other-'+suffix+'@example.test'}).scalar_one()
        with runtime.begin() as c:
            assert c.execute(text('SELECT count(*) FROM staff_users')).scalar_one() == 0
        with runtime.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id',:v,true)"), {'v':str(tenant)})
            c.execute(text("SELECT set_config('app.login_email',:v,true)"), {'v':'auth-'+suffix+'@example.test'})
            rows = c.execute(text('SELECT id FROM staff_users')).scalars().all()
            assert rows == [user]
        # SQLAlchemy session context must be restored after a commit starts a new tx.
        with Session(runtime) as session:
            set_rls_context(session, tenant_id=tenant, user_id=user)
            assert session.execute(text('SELECT id FROM staff_users')).scalars().all() == [user]
            assert session.execute(text("UPDATE staff_users SET full_name='Self Updated' WHERE id=:id"), {'id': user}).rowcount == 1
            assert session.execute(text("UPDATE staff_users SET full_name='Cross User Write' WHERE id=:id"), {'id': other_user}).rowcount == 0
            session.commit()
            assert session.execute(text('SELECT id FROM staff_users')).scalars().all() == [user]
        with runtime.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id',:v,true)"), {'v':str(tenant+999999)})
            c.execute(text("SELECT set_config('app.login_email',:v,true)"), {'v':'auth-'+suffix+'@example.test'})
            assert c.execute(text('SELECT count(*) FROM staff_users')).scalar_one() == 0
    finally:
        with admin.begin() as c:
            c.execute(text('DELETE FROM tenants WHERE slug=:s'), {'s':'rlsauth'+suffix})
        admin.dispose(); runtime.dispose()


def test_staff_self_service_cannot_escalate_role_or_move_branch():
    admin_dsn = os.getenv('TEST_DATABASE_URL')
    if not admin_dsn:
        pytest.skip('TEST_DATABASE_URL is required to seed disposable test records')
    admin, runtime = create_engine(admin_dsn), create_engine(DSN)
    from uuid import uuid4
    suffix = uuid4().hex[:12]
    try:
        with admin.begin() as c:
            tenant = c.execute(text("INSERT INTO tenants(name,slug,active,created_at) VALUES (:n,:s,true,now()) RETURNING id"), {'n':'RLS guard '+suffix,'s':'rlsguard'+suffix}).scalar_one()
            b1 = c.execute(text("INSERT INTO branches(tenant_id,name,code,active) VALUES (:t,'Guard A','GA',true) RETURNING id"), {'t':tenant}).scalar_one()
            b2 = c.execute(text("INSERT INTO branches(tenant_id,name,code,active) VALUES (:t,'Guard B','GB',true) RETURNING id"), {'t':tenant}).scalar_one()
            user = c.execute(text("""INSERT INTO staff_users(tenant_id,branch_id,email,full_name,password_hash,role,active,mfa_enabled,mfa_last_counter,created_at)
              VALUES (:t,:b,:e,'Guard User','hash','CASHIER',true,false,-1,now()) RETURNING id"""), {'t':tenant,'b':b1,'e':'guard-'+suffix+'@example.test'}).scalar_one()
        with runtime.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id',:v,true)"), {'v':str(tenant)})
            c.execute(text("SELECT set_config('app.user_id',:v,true)"), {'v':str(user)})
            c.execute(text("UPDATE staff_users SET full_name='Updated self' WHERE id=:id"), {'id':user})
            with pytest.raises(Exception):
                c.execute(text("UPDATE staff_users SET role='ADMIN' WHERE id=:id"), {'id':user})
        with runtime.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id',:v,true)"), {'v':str(tenant)})
            c.execute(text("SELECT set_config('app.user_id',:v,true)"), {'v':str(user)})
            with pytest.raises(Exception):
                c.execute(text("UPDATE staff_users SET branch_id=:b WHERE id=:id"), {'b':b2,'id':user})
    finally:
        with admin.begin() as c:
            c.execute(text('DELETE FROM tenants WHERE slug=:s'), {'s':'rlsguard'+suffix})
        admin.dispose(); runtime.dispose()
