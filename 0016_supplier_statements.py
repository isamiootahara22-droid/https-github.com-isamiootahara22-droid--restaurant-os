"""Supplier statement import and reconciliation."""
from alembic import op
import sqlalchemy as sa
revision='0016_supplier_statements'
down_revision='0015_supplier_payment_approval'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('supplier_statements',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id'),nullable=False),sa.Column('statement_reference',sa.String(100),nullable=False),sa.Column('statement_date',sa.Date(),nullable=False),sa.Column('opening_balance',sa.Numeric(14,2),nullable=False,server_default='0'),sa.Column('closing_balance',sa.Numeric(14,2),nullable=False),sa.Column('currency',sa.String(3),nullable=False,server_default='EGP'),sa.Column('status',sa.String(20),nullable=False,server_default='IMPORTED'),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('tenant_id','supplier_id','statement_reference',name='uq_supplier_statement_ref'))
    for c in ('tenant_id','branch_id','supplier_id','status'):op.create_index(f'ix_supplier_statements_{c}','supplier_statements',[c])
    op.create_table('supplier_statement_lines',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('statement_id',sa.Integer(),sa.ForeignKey('supplier_statements.id',ondelete='CASCADE'),nullable=False),sa.Column('line_number',sa.Integer(),nullable=False),sa.Column('external_reference',sa.String(120),nullable=False),sa.Column('transaction_date',sa.Date(),nullable=False),sa.Column('description',sa.String(500),nullable=False,server_default=''),sa.Column('amount',sa.Numeric(14,2),nullable=False),sa.Column('matched_payable_entry_id',sa.Integer(),sa.ForeignKey('supplier_payable_entries.id')),sa.Column('match_status',sa.String(20),nullable=False,server_default='UNMATCHED'),sa.Column('variance',sa.Numeric(14,2),nullable=False,server_default='0'),sa.UniqueConstraint('statement_id','line_number',name='uq_supplier_statement_line_number'))
    for c in ('statement_id','external_reference','matched_payable_entry_id','match_status'):op.create_index(f'ix_supplier_statement_lines_{c}','supplier_statement_lines',[c])

def downgrade():
    for c in ('statement_id','external_reference','matched_payable_entry_id','match_status'):op.drop_index(f'ix_supplier_statement_lines_{c}',table_name='supplier_statement_lines')
    op.drop_table('supplier_statement_lines')
    for c in ('tenant_id','branch_id','supplier_id','status'):op.drop_index(f'ix_supplier_statements_{c}',table_name='supplier_statements')
    op.drop_table('supplier_statements')
