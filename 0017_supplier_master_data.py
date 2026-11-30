"""Complete supplier master profile and encrypted bank instructions."""
from alembic import op
import sqlalchemy as sa
revision='0017_supplier_master_data'
down_revision='0016_supplier_statements'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('suppliers',sa.Column('contact_name',sa.String(160),nullable=True))
    op.add_column('suppliers',sa.Column('email',sa.String(254),nullable=True))
    op.add_column('suppliers',sa.Column('phone',sa.String(40),nullable=True))
    op.add_column('suppliers',sa.Column('website',sa.String(255),nullable=True))
    op.add_column('suppliers',sa.Column('billing_address',sa.String(1000),nullable=True))
    op.add_column('suppliers',sa.Column('shipping_address',sa.String(1000),nullable=True))
    op.add_column('suppliers',sa.Column('tax_country_code',sa.String(2),nullable=False,server_default='EG'))
    op.add_column('suppliers',sa.Column('tax_registration_number',sa.String(80),nullable=True))
    op.add_column('suppliers',sa.Column('commercial_registration_number',sa.String(80),nullable=True))
    op.add_column('suppliers',sa.Column('payment_terms_days',sa.Integer(),nullable=False,server_default='30'))
    op.add_column('suppliers',sa.Column('default_currency',sa.String(3),nullable=False,server_default='EGP'))
    op.add_column('suppliers',sa.Column('preferred_payment_method',sa.String(24),nullable=False,server_default='BANK_TRANSFER'))
    op.add_column('suppliers',sa.Column('credit_limit',sa.Numeric(14,2),nullable=False,server_default='0'))
    op.add_column('suppliers',sa.Column('lead_time_days',sa.Integer(),nullable=False,server_default='0'))
    op.add_column('suppliers',sa.Column('notes',sa.String(1000),nullable=True))
    op.add_column('suppliers',sa.Column('bank_details_encrypted',sa.String(4096),nullable=True))
    op.create_index('ix_suppliers_tenant_name','suppliers',['tenant_id','name'])
    op.create_unique_constraint('uq_supplier_tax_registration','suppliers',['tenant_id','tax_registration_number'])

def downgrade():
    op.drop_constraint('uq_supplier_tax_registration','suppliers',type_='unique')
    op.drop_index('ix_suppliers_tenant_name',table_name='suppliers')
    for c in ('bank_details_encrypted','notes','lead_time_days','credit_limit','preferred_payment_method','default_currency','payment_terms_days','commercial_registration_number','tax_registration_number','tax_country_code','shipping_address','billing_address','website','phone','email','contact_name'):
        op.drop_column('suppliers',c)
