"""Two-party cross-branch inventory dispatch and receipt."""
from alembic import op
import sqlalchemy as sa
revision='0021_inter_branch_transfers'
down_revision='0020_inventory_control'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('inter_branch_transfers',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('source_branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),
        sa.Column('destination_branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),
        sa.Column('source_warehouse_id',sa.Integer(),sa.ForeignKey('warehouses.id'),nullable=False),
        sa.Column('destination_warehouse_id',sa.Integer(),sa.ForeignKey('warehouses.id'),nullable=False),
        sa.Column('status',sa.String(24),nullable=False,server_default='DRAFT'),
        sa.Column('reason',sa.String(500),nullable=False),
        sa.Column('idempotency_key',sa.String(128),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('lines',sa.JSON(),nullable=False),
        sa.Column('receipt_events',sa.JSON(),nullable=False,server_default='[]'),
        sa.Column('created_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.Column('dispatched_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.Column('received_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('dispatched_at',sa.DateTime(timezone=True)),
        sa.Column('received_at',sa.DateTime(timezone=True)))
    op.create_index('ix_inter_branch_transfers_tenant_id','inter_branch_transfers',['tenant_id'])
    op.create_index('ix_inter_branch_transfers_source_branch_id','inter_branch_transfers',['source_branch_id'])
    op.create_index('ix_inter_branch_transfers_destination_branch_id','inter_branch_transfers',['destination_branch_id'])
    op.create_index('ix_inter_branch_transfers_status','inter_branch_transfers',['status'])
    op.create_index('ix_inter_branch_transfers_source_warehouse_id','inter_branch_transfers',['source_warehouse_id'])
    op.create_index('ix_inter_branch_transfers_destination_warehouse_id','inter_branch_transfers',['destination_warehouse_id'])
    op.create_unique_constraint('uq_inter_branch_transfer_idempotency','inter_branch_transfers',['tenant_id','idempotency_key'])

def downgrade():
    op.drop_table('inter_branch_transfers')
