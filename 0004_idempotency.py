"""Idempotency records for externally retried operations."""
from alembic import op
import sqlalchemy as sa
revision='0004_idempotency'; down_revision='0003_purchasing_receiving'; branch_labels=None; depends_on=None
def upgrade():
    op.create_table('idempotency_records',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('operation',sa.String(64),nullable=False),
        sa.Column('key',sa.String(128),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('response_json',sa.JSON(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('tenant_id','operation','key',name='uq_idempotency_scope_key'))
    op.create_index('ix_idempotency_records_tenant_id','idempotency_records',['tenant_id'])
def downgrade():
    op.drop_index('ix_idempotency_records_tenant_id',table_name='idempotency_records')
    op.drop_table('idempotency_records')
