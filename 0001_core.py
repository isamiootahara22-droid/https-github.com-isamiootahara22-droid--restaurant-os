"""Initial tenant, catalog, POS order and payment tables."""
from alembic import op
import sqlalchemy as sa
revision='0001_core';down_revision=None;branch_labels=None;depends_on=None
def upgrade():
    op.create_table('tenants',sa.Column('id',sa.Integer,primary_key=True),sa.Column('name',sa.String(160),nullable=False),sa.Column('slug',sa.String(80),nullable=False,unique=True),sa.Column('active',sa.Boolean,nullable=False,server_default=sa.true()),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('branches',sa.Column('id',sa.Integer,primary_key=True),sa.Column('tenant_id',sa.Integer,sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('name',sa.String(160),nullable=False),sa.Column('code',sa.String(40),nullable=False),sa.Column('active',sa.Boolean,nullable=False,server_default=sa.true()),sa.UniqueConstraint('tenant_id','code'))
    op.create_index('ix_branches_tenant_id','branches',['tenant_id'])
    op.create_table('categories',sa.Column('id',sa.Integer,primary_key=True),sa.Column('tenant_id',sa.Integer,sa.ForeignKey('tenants.id'),nullable=False),sa.Column('name',sa.String(100),nullable=False),sa.Column('active',sa.Boolean,nullable=False,server_default=sa.true()),sa.UniqueConstraint('tenant_id','name'))
    op.create_index('ix_categories_tenant_id','categories',['tenant_id'])
    op.create_table('products',sa.Column('id',sa.Integer,primary_key=True),sa.Column('tenant_id',sa.Integer,sa.ForeignKey('tenants.id'),nullable=False),sa.Column('category_id',sa.Integer,sa.ForeignKey('categories.id')),sa.Column('name',sa.String(160),nullable=False),sa.Column('sku',sa.String(80),nullable=False),sa.Column('price',sa.Numeric(12,2),nullable=False),sa.Column('active',sa.Boolean,nullable=False,server_default=sa.true()),sa.Column('description',sa.Text),sa.UniqueConstraint('tenant_id','sku'))
    op.create_index('ix_products_tenant_id','products',['tenant_id'])
    op.create_table('orders',sa.Column('id',sa.Integer,primary_key=True),sa.Column('tenant_id',sa.Integer,sa.ForeignKey('tenants.id'),nullable=False),sa.Column('branch_id',sa.Integer,sa.ForeignKey('branches.id'),nullable=False),sa.Column('order_number',sa.String(50),nullable=False),sa.Column('order_type',sa.String(24),nullable=False),sa.Column('status',sa.String(24),nullable=False),sa.Column('subtotal',sa.Numeric(12,2),nullable=False),sa.Column('discount',sa.Numeric(12,2),nullable=False),sa.Column('total',sa.Numeric(12,2),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_orders_tenant_id','orders',['tenant_id']);op.create_index('ix_orders_branch_id','orders',['branch_id']);op.create_index('ix_orders_tenant_branch_created','orders',['tenant_id','branch_id','created_at'])
    op.create_table('order_items',sa.Column('id',sa.Integer,primary_key=True),sa.Column('order_id',sa.Integer,sa.ForeignKey('orders.id',ondelete='CASCADE'),nullable=False),sa.Column('product_id',sa.Integer,sa.ForeignKey('products.id'),nullable=False),sa.Column('product_name_snapshot',sa.String(160),nullable=False),sa.Column('quantity',sa.Integer,nullable=False),sa.Column('unit_price',sa.Numeric(12,2),nullable=False),sa.Column('line_total',sa.Numeric(12,2),nullable=False))
    op.create_index('ix_order_items_order_id','order_items',['order_id'])
    op.create_table('payments',sa.Column('id',sa.Integer,primary_key=True),sa.Column('order_id',sa.Integer,sa.ForeignKey('orders.id',ondelete='CASCADE'),nullable=False),sa.Column('method',sa.String(32),nullable=False),sa.Column('amount',sa.Numeric(12,2),nullable=False),sa.Column('status',sa.String(24),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_payments_order_id','payments',['order_id'])
def downgrade():
    for table in ['payments','order_items','orders','products','categories','branches','tenants']:op.drop_table(table)
