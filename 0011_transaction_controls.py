"""Add auditable refund and void records."""
from alembic import op
import sqlalchemy as sa
revision='0011_transaction_controls'
down_revision='0010_mfa'
branch_labels=None
depends_on=None
def upgrade():
    op.create_table('payment_reversals',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),sa.Column('order_id',sa.Integer(),sa.ForeignKey('orders.id',ondelete='CASCADE'),nullable=False),sa.Column('payment_id',sa.Integer(),sa.ForeignKey('payments.id',ondelete='SET NULL')),sa.Column('operation',sa.String(16),nullable=False),sa.Column('amount',sa.Numeric(12,2),nullable=False,server_default='0'),sa.Column('reason',sa.String(500),nullable=False),sa.Column('idempotency_key',sa.String(128),nullable=False),sa.Column('actor_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),sa.Column('actor_role',sa.String(32),nullable=False,server_default='SYSTEM'),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_payment_reversals_tenant_id','payment_reversals',['tenant_id']);op.create_index('ix_payment_reversals_branch_id','payment_reversals',['branch_id']);op.create_index('ix_payment_reversals_order_id','payment_reversals',['order_id']);op.create_index('ix_payment_reversals_payment_id','payment_reversals',['payment_id']);op.create_unique_constraint('uq_payment_reversal_idempotency','payment_reversals',['tenant_id','operation','idempotency_key'])
def downgrade():
    op.drop_constraint('uq_payment_reversal_idempotency','payment_reversals',type_='unique')
    for n in ['ix_payment_reversals_payment_id','ix_payment_reversals_order_id','ix_payment_reversals_branch_id','ix_payment_reversals_tenant_id']:op.drop_index(n,table_name='payment_reversals')
    op.drop_table('payment_reversals')
