"""Authentication-safe staff and auth-child RLS policies.

Login/bootstrap use transaction-local tenant + login_email context. Authenticated
requests use signed-token tenant + user_id context. Refresh token tenant prefix is
only a namespace selector; the stored SHA-256 token hash remains the credential.
"""
from alembic import op
revision = '0025_auth_staff_rls'
down_revision = '0024_financial_audit_ledger'
branch_labels = None
depends_on = None

def upgrade():
    # Staff self-lookup for token validation, tenant-scoped email lookup for login,
    # and tenant-admin visibility for staff administration.
    op.execute('ALTER TABLE staff_users ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE staff_users FORCE ROW LEVEL SECURITY')
    op.execute('DROP POLICY IF EXISTS staff_auth_scope ON staff_users')
    op.execute("""CREATE POLICY staff_auth_scope ON staff_users
      USING (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint
        AND (
          id = NULLIF(current_setting('app.user_id', true), '')::bigint
          OR lower(email) = lower(NULLIF(current_setting('app.login_email', true), ''))
          OR current_setting('app.is_admin', true) = 'true'
          OR current_setting('app.auth_token_lookup', true) = 'true'
        )
      )
      WITH CHECK (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint
        AND current_setting('app.is_admin', true) = 'true'
      )""")
    for table in ('mfa_recovery_codes', 'auth_refresh_tokens'):
        op.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        op.execute(f'DROP POLICY IF EXISTS auth_child_scope ON {table}')
        op.execute(f"""CREATE POLICY auth_child_scope ON {table}
          USING (EXISTS (SELECT 1 FROM staff_users u WHERE u.id = {table}.user_id))
          WITH CHECK (EXISTS (SELECT 1 FROM staff_users u WHERE u.id = {table}.user_id))""")

def downgrade():
    for table in ('mfa_recovery_codes', 'auth_refresh_tokens'):
        op.execute(f'DROP POLICY IF EXISTS auth_child_scope ON {table}')
        op.execute(f'ALTER TABLE {table} DISABLE ROW LEVEL SECURITY')
    op.execute('DROP POLICY IF EXISTS staff_auth_scope ON staff_users')
    op.execute('ALTER TABLE staff_users DISABLE ROW LEVEL SECURITY')
