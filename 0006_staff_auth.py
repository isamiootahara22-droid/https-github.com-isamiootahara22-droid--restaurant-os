"""staff authentication and rotating refresh tokens"""
from alembic import op
import sqlalchemy as sa
revision='0006_staff_auth'; down_revision='0005_cash_management'; branch_labels=None; depends_on=None
def upgrade():
    op.create_table('staff_users',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='SET NULL'),nullable=True),sa.Column('email',sa.String(254),nullable=False),sa.Column('full_name',sa.String(160),nullable=False),sa.Column('password_hash',sa.String(256),nullable=False),sa.Column('role',sa.String(32),nullable=False,server_default='CASHIER'),sa.Column('active',sa.Boolean(),nullable=False,server_default=sa.true()),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('tenant_id','email',name='uq_staff_user_tenant_email'))
    op.create_index('ix_staff_users_tenant_id','staff_users',['tenant_id']);op.create_index('ix_staff_users_branch_id','staff_users',['branch_id']);op.create_index('ix_staff_users_email','staff_users',['email'])
    op.create_table('auth_refresh_tokens',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='CASCADE'),nullable=False),sa.Column('token_hash',sa.String(64),nullable=False),sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),sa.Column('revoked_at',sa.DateTime(timezone=True),nullable=True),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('token_hash',name='uq_auth_refresh_tokens_token_hash'))
    op.create_index('ix_auth_refresh_tokens_user_id','auth_refresh_tokens',['user_id']);op.create_index('ix_auth_refresh_tokens_token_hash','auth_refresh_tokens',['token_hash'])
def downgrade():
    op.drop_table('auth_refresh_tokens');op.drop_table('staff_users')
