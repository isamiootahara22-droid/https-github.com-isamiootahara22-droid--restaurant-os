"""persistent audit trail for authenticated business writes"""
from alembic import op
import sqlalchemy as sa
revision='0007_audit_events'; down_revision='0006_staff_auth'; branch_labels=None; depends_on=None
def upgrade():
    op.create_table('audit_events',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='SET NULL'),nullable=True),sa.Column('actor_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL'),nullable=True),sa.Column('actor_email',sa.String(254),nullable=False),sa.Column('actor_role',sa.String(32),nullable=False),sa.Column('action',sa.String(16),nullable=False),sa.Column('resource',sa.String(120),nullable=False),sa.Column('outcome',sa.String(16),nullable=False),sa.Column('status_code',sa.Integer(),nullable=False),sa.Column('ip_address',sa.String(64),nullable=True),sa.Column('user_agent',sa.String(300),nullable=True),sa.Column('request_id',sa.String(64),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    for col in ('tenant_id','branch_id','actor_user_id','request_id','created_at'): op.create_index(f'ix_audit_events_{col}','audit_events',[col])
    op.create_index('ix_audit_tenant_created','audit_events',['tenant_id','created_at']);op.create_index('ix_audit_branch_created','audit_events',['branch_id','created_at'])
def downgrade():
    op.drop_table('audit_events')
