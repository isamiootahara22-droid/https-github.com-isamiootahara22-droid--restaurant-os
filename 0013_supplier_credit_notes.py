"""Add supplier credit notes and payable adjustment subledger."""
from alembic import op
import sqlalchemy as sa
revision='0013_supplier_credit_notes'
down_revision='0012_supplier_returns'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('supplier_credit_notes',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),
        sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id'),nullable=False),
        sa.Column('supplier_return_id',sa.Integer(),sa.ForeignKey('supplier_returns.id'),nullable=False),
        sa.Column('credit_note_number',sa.String(48),nullable=False),
        sa.Column('currency',sa.String(3),nullable=False,server_default='EGP'),
        sa.Column('amount',sa.Numeric(14,2),nullable=False),
        sa.Column('status',sa.String(16),nullable=False,server_default='PENDING'),
        sa.Column('description',sa.String(500),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('approved_at',sa.DateTime(timezone=True)),
        sa.Column('approved_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.UniqueConstraint('tenant_id','supplier_return_id',name='uq_supplier_credit_note_return'),
        sa.UniqueConstraint('tenant_id','credit_note_number',name='uq_supplier_credit_note_number'))
    for col in ('tenant_id','branch_id','supplier_id','supplier_return_id','status'):
        op.create_index(f'ix_supplier_credit_notes_{col}','supplier_credit_notes',[col])
    op.create_table('supplier_payable_entries',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),
        sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id'),nullable=False),
        sa.Column('entry_type',sa.String(32),nullable=False),
        sa.Column('amount',sa.Numeric(14,2),nullable=False),
        sa.Column('currency',sa.String(3),nullable=False,server_default='EGP'),
        sa.Column('source_type',sa.String(32),nullable=False),
        sa.Column('source_id',sa.String(64),nullable=False),
        sa.Column('description',sa.String(500),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('actor_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.UniqueConstraint('tenant_id','source_type','source_id',name='uq_supplier_payable_source'))
    for col in ('tenant_id','branch_id','supplier_id'):
        op.create_index(f'ix_supplier_payable_entries_{col}','supplier_payable_entries',[col])

def downgrade():
    for col in ('tenant_id','branch_id','supplier_id'):
        op.drop_index(f'ix_supplier_payable_entries_{col}',table_name='supplier_payable_entries')
    op.drop_table('supplier_payable_entries')
    for col in ('tenant_id','branch_id','supplier_id','supplier_return_id','status'):
        op.drop_index(f'ix_supplier_credit_notes_{col}',table_name='supplier_credit_notes')
    op.drop_table('supplier_credit_notes')
