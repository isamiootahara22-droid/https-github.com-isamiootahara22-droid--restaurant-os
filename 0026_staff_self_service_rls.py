"""Permit authenticated staff to update their own profile/MFA state.

The initial auth RLS policy allowed self reads but restricted every staff row
write to tenant admins. This corrective policy keeps tenant/admin boundaries,
allows self-service writes, and prevents refresh-token lookup context from
becoming a write privilege.
"""
from alembic import op

revision = '0026_staff_self_write'
down_revision = '0025_auth_staff_rls'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('DROP POLICY IF EXISTS staff_auth_scope ON staff_users')
    op.execute("""CREATE POLICY staff_auth_scope ON staff_users
      USING (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint
        AND (
          id = NULLIF(current_setting('app.user_id', true), '')::bigint
          OR lower(email) = lower(NULLIF(current_setting('app.login_email', true), ''))
          OR current_setting('app.is_admin', true) = 'true'
        )
      )
      WITH CHECK (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint
        AND (
          id = NULLIF(current_setting('app.user_id', true), '')::bigint
          OR current_setting('app.is_admin', true) = 'true'
        )
      )""")


def downgrade():
    op.execute('DROP POLICY IF EXISTS staff_auth_scope ON staff_users')
    op.execute("""CREATE POLICY staff_auth_scope ON staff_users
      USING (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint
        AND (
          id = NULLIF(current_setting('app.user_id', true), '')::bigint
          OR lower(email) = lower(NULLIF(current_setting('app.login_email', true), ''))
          OR current_setting('app.is_admin', true) = 'true'
        )
      )
      WITH CHECK (
        tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint
        AND current_setting('app.is_admin', true) = 'true'
      )""")
