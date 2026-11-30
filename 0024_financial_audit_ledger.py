"""Append-only hash-chained financial audit ledger."""
from alembic import op
import sqlalchemy as sa
revision='0024_financial_audit_ledger'
down_revision='0023_kitchen_display'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('financial_audit_events',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='SET NULL')),
        sa.Column('actor_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.Column('actor_email',sa.String(254),nullable=False),
        sa.Column('actor_role',sa.String(32),nullable=False),
        sa.Column('event_type',sa.String(64),nullable=False),
        sa.Column('entity_type',sa.String(64),nullable=False),
        sa.Column('entity_id',sa.String(80),nullable=False),
        sa.Column('payload',sa.JSON(),nullable=False),
        sa.Column('previous_hash',sa.String(64),nullable=False),
        sa.Column('event_hash',sa.String(64),nullable=False,unique=True),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index('ix_financial_audit_tenant_created','financial_audit_events',['tenant_id','created_at','id'])
    op.create_index('ix_financial_audit_branch_created','financial_audit_events',['branch_id','created_at'])
    dialect=op.get_bind().dialect.name
    if dialect=='sqlite':
        op.execute("CREATE TRIGGER financial_audit_no_update BEFORE UPDATE ON financial_audit_events BEGIN SELECT RAISE(ABORT, 'financial audit events are append-only'); END")
        op.execute("CREATE TRIGGER financial_audit_no_delete BEFORE DELETE ON financial_audit_events BEGIN SELECT RAISE(ABORT, 'financial audit events are append-only'); END")
    elif dialect=='postgresql':
        op.execute("CREATE FUNCTION reject_financial_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'financial audit events are append-only'; END; $$")
        op.execute("CREATE TRIGGER financial_audit_no_mutation BEFORE UPDATE OR DELETE ON financial_audit_events FOR EACH ROW EXECUTE FUNCTION reject_financial_audit_mutation()")

def downgrade():
    dialect=op.get_bind().dialect.name
    if dialect=='sqlite':
        op.execute('DROP TRIGGER IF EXISTS financial_audit_no_update')
        op.execute('DROP TRIGGER IF EXISTS financial_audit_no_delete')
    elif dialect=='postgresql':
        op.execute('DROP TRIGGER IF EXISTS financial_audit_no_mutation ON financial_audit_events')
        op.execute('DROP FUNCTION IF EXISTS reject_financial_audit_mutation()')
    op.drop_index('ix_financial_audit_branch_created',table_name='financial_audit_events')
    op.drop_index('ix_financial_audit_tenant_created',table_name='financial_audit_events')
    op.drop_table('financial_audit_events')
