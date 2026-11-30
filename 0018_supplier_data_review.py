"""Supplier-submitted data review workflow."""
from alembic import op
import sqlalchemy as sa

revision='0018_supplier_data_review'
down_revision='0017_supplier_master_data'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table(
        'supplier_data_submissions',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('supplier_id',sa.Integer(),sa.ForeignKey('suppliers.id',ondelete='CASCADE'),nullable=False),
        sa.Column('category',sa.String(40),nullable=False),
        sa.Column('submitted_data',sa.JSON(),nullable=False),
        sa.Column('source',sa.String(24),nullable=False,server_default='SUPPLIER'),
        sa.Column('submitter_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL'),nullable=True),
        sa.Column('submitter_role',sa.String(32),nullable=False,server_default='UNKNOWN'),
        sa.Column('status',sa.String(20),nullable=False,server_default='PENDING'),
        sa.Column('review_note',sa.String(1000),nullable=True),
        sa.Column('reviewer_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL'),nullable=True),
        sa.Column('reviewed_at',sa.DateTime(timezone=True),nullable=True),
        sa.Column('version',sa.Integer(),nullable=False,server_default='1'),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
    )
    op.create_index('ix_supplier_submission_tenant_status','supplier_data_submissions',['tenant_id','status','created_at'])
    op.create_index('ix_supplier_data_submissions_tenant_id','supplier_data_submissions',['tenant_id'])
    op.create_index('ix_supplier_data_submissions_supplier_id','supplier_data_submissions',['supplier_id'])
    op.create_index('ix_supplier_data_submissions_category','supplier_data_submissions',['category'])
    op.create_index('ix_supplier_data_submissions_status','supplier_data_submissions',['status'])
    op.create_index('ix_supplier_data_submissions_created_at','supplier_data_submissions',['created_at'])

def downgrade():
    op.drop_table('supplier_data_submissions')
