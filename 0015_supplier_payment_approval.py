"""Require approval before supplier payments reduce AP."""
from alembic import op
import sqlalchemy as sa
revision='0015_supplier_payment_approval'
down_revision='0014_accounts_payable'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('supplier_payments', sa.Column('invoice_id', sa.Integer(), sa.ForeignKey('supplier_invoices.id'), nullable=True))
    op.add_column('supplier_payments', sa.Column('status', sa.String(16), nullable=False, server_default='PENDING'))
    op.add_column('supplier_payments', sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('supplier_payments', sa.Column('approved_by_user_id', sa.Integer(), sa.ForeignKey('staff_users.id', ondelete='SET NULL'), nullable=True))
    op.add_column('supplier_payments', sa.Column('rejection_reason', sa.String(500), nullable=True))
    op.create_index('ix_supplier_payments_status','supplier_payments',['status'])
    # Existing historical payments were already allocated; preserve their approved state.
    op.execute("UPDATE supplier_payments SET status='APPROVED'")

def downgrade():
    op.drop_index('ix_supplier_payments_status',table_name='supplier_payments')
    for c in ('rejection_reason','approved_by_user_id','approved_at','status','invoice_id'):
        op.drop_column('supplier_payments',c)
