"""Order-linked kitchen tickets and item workflow."""
from alembic import op
import sqlalchemy as sa
revision='0023_kitchen_display'
down_revision='0022_recipe_versioning'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('kitchen_tickets',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),
        sa.Column('order_id',sa.Integer(),sa.ForeignKey('orders.id',ondelete='CASCADE'),nullable=False),
        sa.Column('order_number',sa.String(50),nullable=False),sa.Column('order_type',sa.String(24),nullable=False),
        sa.Column('status',sa.String(20),nullable=False,server_default='NEW'),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('started_at',sa.DateTime(timezone=True)),sa.Column('ready_at',sa.DateTime(timezone=True)),sa.Column('served_at',sa.DateTime(timezone=True)),
        sa.UniqueConstraint('order_id',name='uq_kitchen_ticket_order'))
    op.create_index('ix_kitchen_tickets_tenant_id','kitchen_tickets',['tenant_id'])
    op.create_index('ix_kitchen_tickets_branch_id','kitchen_tickets',['branch_id'])
    op.create_index('ix_kitchen_tickets_order_id','kitchen_tickets',['order_id'])
    op.create_index('ix_kitchen_tickets_status','kitchen_tickets',['status'])
    op.create_table('kitchen_ticket_items',
        sa.Column('id',sa.Integer(),primary_key=True),sa.Column('ticket_id',sa.Integer(),sa.ForeignKey('kitchen_tickets.id',ondelete='CASCADE'),nullable=False),
        sa.Column('order_item_id',sa.Integer(),sa.ForeignKey('order_items.id',ondelete='SET NULL')),
        sa.Column('product_name',sa.String(160),nullable=False),sa.Column('quantity',sa.Integer(),nullable=False),
        sa.Column('station',sa.String(80),nullable=False,server_default='GENERAL'),sa.Column('status',sa.String(20),nullable=False,server_default='NEW'),
        sa.Column('note',sa.Text()),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('started_at',sa.DateTime(timezone=True)),sa.Column('ready_at',sa.DateTime(timezone=True)))
    op.create_index('ix_kitchen_ticket_items_ticket_id','kitchen_ticket_items',['ticket_id'])
    op.create_index('ix_kitchen_ticket_items_status','kitchen_ticket_items',['status'])

def downgrade():
    op.drop_table('kitchen_ticket_items')
    op.drop_table('kitchen_tickets')
