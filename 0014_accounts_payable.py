"""Supplier invoices, payments and AP allocations."""
from alembic import op
import sqlalchemy as sa
revision='0014_accounts_payable'
down_revision='0013_supplier_credit_notes'
branch_labels=None
depends_on=None
def upgrade():
    op.create_table('supplier_invoices',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id'),nullable=False),sa.Column('goods_receipt_id',sa.Integer(),sa.ForeignKey('goods_receipts.id')),sa.Column('invoice_number',sa.String(80),nullable=False),sa.Column('invoice_date',sa.Date(),nullable=False),sa.Column('due_date',sa.Date(),nullable=False),sa.Column('amount',sa.Numeric(14,2),nullable=False),sa.Column('currency',sa.String(3),nullable=False,server_default='EGP'),sa.Column('status',sa.String(20),nullable=False,server_default='OPEN'),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('tenant_id','supplier_id','invoice_number',name='uq_supplier_invoice_number'))
    for c in ('tenant_id','branch_id','supplier_id','goods_receipt_id','status'): op.create_index(f'ix_supplier_invoices_{c}','supplier_invoices',[c])
    op.create_table('supplier_payments',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id'),nullable=False),sa.Column('payment_reference',sa.String(100),nullable=False),sa.Column('payment_method',sa.String(24),nullable=False),sa.Column('amount',sa.Numeric(14,2),nullable=False),sa.Column('currency',sa.String(3),nullable=False,server_default='EGP'),sa.Column('paid_at',sa.DateTime(timezone=True),nullable=False),sa.Column('actor_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),sa.UniqueConstraint('tenant_id','supplier_id','payment_reference',name='uq_supplier_payment_reference'))
    for c in ('tenant_id','branch_id','supplier_id'): op.create_index(f'ix_supplier_payments_{c}','supplier_payments',[c])
    op.create_table('supplier_ap_allocations',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id'),nullable=False),sa.Column('invoice_id',sa.Integer(),sa.ForeignKey('supplier_invoices.id'),nullable=False),sa.Column('payment_id',sa.Integer(),sa.ForeignKey('supplier_payments.id')),sa.Column('credit_note_id',sa.Integer(),sa.ForeignKey('supplier_credit_notes.id')),sa.Column('amount',sa.Numeric(14,2),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    for c in ('tenant_id','branch_id','supplier_id','invoice_id','payment_id','credit_note_id'): op.create_index(f'ix_supplier_ap_allocations_{c}','supplier_ap_allocations',[c])
def downgrade():
    for c in ('tenant_id','branch_id','supplier_id','invoice_id','payment_id','credit_note_id'): op.drop_index(f'ix_supplier_ap_allocations_{c}',table_name='supplier_ap_allocations')
    op.drop_table('supplier_ap_allocations')
    for c in ('tenant_id','branch_id','supplier_id'): op.drop_index(f'ix_supplier_payments_{c}',table_name='supplier_payments')
    op.drop_table('supplier_payments')
    for c in ('tenant_id','branch_id','supplier_id','goods_receipt_id','status'): op.drop_index(f'ix_supplier_invoices_{c}',table_name='supplier_invoices')
    op.drop_table('supplier_invoices')
