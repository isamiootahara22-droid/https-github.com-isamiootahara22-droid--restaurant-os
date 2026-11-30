"""Inventory count, waste, adjustment, transfer and reversal documents."""
from alembic import op
import sqlalchemy as sa
revision='0020_inventory_control'
down_revision='0019_supplier_governance'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('inventory_operations',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),
        sa.Column('operation_type',sa.String(24),nullable=False),
        sa.Column('status',sa.String(20),nullable=False,server_default='DRAFT'),
        sa.Column('warehouse_id',sa.Integer(),sa.ForeignKey('warehouses.id'),nullable=False),
        sa.Column('target_warehouse_id',sa.Integer(),sa.ForeignKey('warehouses.id')),
        sa.Column('reason',sa.String(500),nullable=False),
        sa.Column('idempotency_key',sa.String(128),nullable=False),
        sa.Column('request_hash',sa.String(64),nullable=False),
        sa.Column('lines',sa.JSON(),nullable=False),
        sa.Column('reversal_of_id',sa.Integer(),sa.ForeignKey('inventory_operations.id')),
        sa.Column('created_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.Column('posted_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('posted_at',sa.DateTime(timezone=True)))
    op.create_index('ix_inventory_operations_tenant_id','inventory_operations',['tenant_id'])
    op.create_index('ix_inventory_operations_branch_id','inventory_operations',['branch_id'])
    op.create_index('ix_inventory_operations_operation_type','inventory_operations',['operation_type'])
    op.create_index('ix_inventory_operations_status','inventory_operations',['status'])
    op.create_index('ix_inventory_operations_warehouse_id','inventory_operations',['warehouse_id'])
    op.create_index('ix_inventory_operations_target_warehouse_id','inventory_operations',['target_warehouse_id'])
    op.create_unique_constraint('uq_inventory_operation_idempotency','inventory_operations',['tenant_id','idempotency_key'])
    op.create_unique_constraint('uq_inventory_operation_reversal','inventory_operations',['reversal_of_id'])

def downgrade():
    op.drop_table('inventory_operations')
