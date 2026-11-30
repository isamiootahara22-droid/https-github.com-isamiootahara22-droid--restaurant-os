"""Supplier contacts, compliance document register and verified bank gate."""
from alembic import op
import sqlalchemy as sa

revision='0019_supplier_governance'
down_revision='0018_supplier_data_review'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('supplier_data_submissions',sa.Column('applied_at',sa.DateTime(timezone=True),nullable=True))
    op.add_column('supplier_data_submissions',sa.Column('applied_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL'),nullable=True))
    op.add_column('supplier_data_submissions',sa.Column('applied_fields',sa.JSON(),nullable=True))
    op.add_column('suppliers',sa.Column('payment_terms_confirmed',sa.Boolean(),nullable=False,server_default=sa.false()))
    op.add_column('suppliers',sa.Column('lead_time_confirmed',sa.Boolean(),nullable=False,server_default=sa.false()))
    op.add_column('suppliers',sa.Column('bank_details_verified_at',sa.DateTime(timezone=True),nullable=True))
    op.add_column('suppliers',sa.Column('bank_details_verified_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL'),nullable=True))
    op.create_table('supplier_contacts',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id',ondelete='CASCADE'),nullable=False),
        sa.Column('full_name',sa.String(160),nullable=False),sa.Column('job_title',sa.String(100)),
        sa.Column('email',sa.String(254)),sa.Column('phone',sa.String(40)),
        sa.Column('is_primary',sa.Boolean(),nullable=False,server_default=sa.false()),
        sa.Column('active',sa.Boolean(),nullable=False,server_default=sa.true()),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('supplier_id','email',name='uq_supplier_contact_email'))
    op.create_index('ix_supplier_contacts_tenant_id','supplier_contacts',['tenant_id'])
    op.create_index('ix_supplier_contacts_supplier_id','supplier_contacts',['supplier_id'])
    op.create_table('supplier_documents',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id',ondelete='CASCADE'),nullable=False),
        sa.Column('document_type',sa.String(48),nullable=False),sa.Column('document_name',sa.String(180),nullable=False),
        sa.Column('document_reference',sa.String(100),nullable=False),sa.Column('issue_date',sa.Date()),sa.Column('expiry_date',sa.Date()),
        sa.Column('status',sa.String(20),nullable=False,server_default='PENDING'),sa.Column('review_note',sa.String(1000)),
        sa.Column('reviewed_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.Column('reviewed_at',sa.DateTime(timezone=True)),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('tenant_id','supplier_id','document_type','document_reference',name='uq_supplier_document_reference'))
    op.create_index('ix_supplier_documents_tenant_id','supplier_documents',['tenant_id'])
    op.create_index('ix_supplier_documents_supplier_id','supplier_documents',['supplier_id'])
    op.create_index('ix_supplier_documents_document_type','supplier_documents',['document_type'])
    op.create_index('ix_supplier_documents_expiry_date','supplier_documents',['expiry_date'])
    op.create_index('ix_supplier_documents_status','supplier_documents',['status'])

def downgrade():
    op.drop_table('supplier_documents')
    op.drop_table('supplier_contacts')
    op.drop_column('suppliers','bank_details_verified_by_user_id')
    op.drop_column('suppliers','lead_time_confirmed')
    op.drop_column('suppliers','payment_terms_confirmed')
    op.drop_column('supplier_data_submissions','applied_fields')
    op.drop_column('supplier_data_submissions','applied_by_user_id')
    op.drop_column('supplier_data_submissions','applied_at')
    op.drop_column('suppliers','bank_details_verified_at')
