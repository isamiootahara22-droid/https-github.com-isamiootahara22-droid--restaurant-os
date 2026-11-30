"""Add MFA enrollment and one-time recovery codes."""
from alembic import op
import sqlalchemy as sa
revision='0010_mfa'
down_revision='0009_auth_sessions'
branch_labels=None
depends_on=None
def upgrade():
    op.add_column('staff_users',sa.Column('mfa_enabled',sa.Boolean(),nullable=False,server_default=sa.false()))
    op.add_column('staff_users',sa.Column('mfa_secret_enc',sa.String(length=512),nullable=True))
    op.add_column('staff_users',sa.Column('mfa_last_counter',sa.Integer(),nullable=False,server_default='-1'))
    op.create_table('mfa_recovery_codes',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='CASCADE'),nullable=False),sa.Column('code_hash',sa.String(length=64),nullable=False),sa.Column('used_at',sa.DateTime(timezone=True)),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_mfa_recovery_codes_user_id','mfa_recovery_codes',['user_id'])
    op.create_index('ix_mfa_recovery_codes_code_hash','mfa_recovery_codes',['code_hash'])
def downgrade():
    op.drop_index('ix_mfa_recovery_codes_code_hash',table_name='mfa_recovery_codes');op.drop_index('ix_mfa_recovery_codes_user_id',table_name='mfa_recovery_codes');op.drop_table('mfa_recovery_codes')
    op.drop_column('staff_users','mfa_last_counter');op.drop_column('staff_users','mfa_secret_enc');op.drop_column('staff_users','mfa_enabled')
