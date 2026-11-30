"""Prevent self-service RLS identities from escalating staff privileges.

RLS row checks constrain which staff row is writable. This trigger additionally
constrains which columns a non-admin identity may change, including for direct SQL.
"""
from alembic import op

revision = '0027_staff_privilege_guard'
down_revision = '0026_staff_self_write'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE OR REPLACE FUNCTION restaurant_os_guard_staff_privilege_changes()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
      IF current_setting('app.is_admin', true) IS DISTINCT FROM 'true' THEN
        IF NEW.id IS DISTINCT FROM OLD.id
          OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
          OR NEW.branch_id IS DISTINCT FROM OLD.branch_id
          OR NEW.email IS DISTINCT FROM OLD.email
          OR NEW.role IS DISTINCT FROM OLD.role
          OR NEW.active IS DISTINCT FROM OLD.active
          OR NEW.created_at IS DISTINCT FROM OLD.created_at
        THEN
          RAISE EXCEPTION 'staff privilege and identity fields require tenant administrator context'
            USING ERRCODE = '42501';
        END IF;
      END IF;
      RETURN NEW;
    END;
    $$;
    """)
    op.execute("DROP TRIGGER IF EXISTS trg_guard_staff_privilege_changes ON staff_users")
    op.execute("""
    CREATE TRIGGER trg_guard_staff_privilege_changes
    BEFORE UPDATE ON staff_users
    FOR EACH ROW EXECUTE FUNCTION restaurant_os_guard_staff_privilege_changes()
    """)


def downgrade():
    op.execute('DROP TRIGGER IF EXISTS trg_guard_staff_privilege_changes ON staff_users')
    op.execute('DROP FUNCTION IF EXISTS restaurant_os_guard_staff_privilege_changes()')
