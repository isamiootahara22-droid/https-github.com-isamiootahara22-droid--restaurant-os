"""Add auditable partial supplier returns and stock ledger movements."""
from alembic import op
import sqlalchemy as sa
revision='0012_supplier_returns'
down_revision='0011_transaction_controls'
branch_labels=None
depends_on=None
def upgrade():
    op.create_table('supplier_returns',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),sa.Column('warehouse_id',sa.Integer(),sa.ForeignKey('warehouses.id'),nullable=False),sa.Column('goods_receipt_id',sa.Integer(),sa.ForeignKey('goods_receipts.id'),nullable=False),sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id'),nullable=False),sa.Column('reason',sa.String(500),nullable=False),sa.Column('idempotency_key',sa.String(128),nullable=False),sa.Column('actor_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_supplier_returns_tenant_id','supplier_returns',['tenant_id']);op.create_index('ix_supplier_returns_branch_id','supplier_returns',['branch_id']);op.create_index('ix_supplier_returns_warehouse_id','supplier_returns',['warehouse_id']);op.create_index('ix_supplier_returns_goods_receipt_id','supplier_returns',['goods_receipt_id']);op.create_index('ix_supplier_returns_supplier_id','supplier_returns',['supplier_id'])
    op.create_unique_constraint('uq_supplier_return_idempotency','supplier_returns',['tenant_id','idempotency_key'])
    op.create_table('supplier_return_lines',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('supplier_return_id',sa.Integer(),sa.ForeignKey('supplier_returns.id',ondelete='CASCADE'),nullable=False),sa.Column('goods_receipt_line_id',sa.Integer(),sa.ForeignKey('goods_receipt_lines.id'),nullable=False),sa.Column('ingredient_id',sa.Integer(),sa.ForeignKey('ingredients.id'),nullable=False),sa.Column('quantity',sa.Numeric(18,6),nullable=False),sa.Column('unit',sa.String(24),nullable=False),sa.Column('unit_cost',sa.Numeric(18,6),nullable=False))
    for col in ('supplier_return_id','goods_receipt_line_id','ingredient_id'): op.create_index(f'ix_supplier_return_lines_{col}','supplier_return_lines',[col])
def downgrade():
    for col in ('supplier_return_id','goods_receipt_line_id','ingredient_id'): op.drop_index(f'ix_supplier_return_lines_{col}',table_name='supplier_return_lines')
    op.drop_table('supplier_return_lines');op.drop_constraint('uq_supplier_return_idempotency','supplier_returns',type_='unique')
    for col in ('supplier_id','goods_receipt_id','warehouse_id','branch_id','tenant_id'): op.drop_index(f'ix_supplier_returns_{col}','supplier_returns')
    op.drop_table('supplier_returns')
