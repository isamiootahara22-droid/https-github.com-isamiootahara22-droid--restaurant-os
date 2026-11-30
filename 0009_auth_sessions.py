"""track refresh-token families as manageable device sessions"""
from alembic import op
import sqlalchemy as sa
revision='0009_auth_sessions'; down_revision='0008_auth_security'; branch_labels=None; depends_on=None
def upgrade():
    op.add_column('auth_refresh_tokens',sa.Column('session_id',sa.String(36),nullable=True))
    op.add_column('auth_refresh_tokens',sa.Column('device_name',sa.String(120),nullable=True))
    op.add_column('auth_refresh_tokens',sa.Column('ip_address',sa.String(64),nullable=True))
    op.add_column('auth_refresh_tokens',sa.Column('user_agent',sa.String(300),nullable=True))
    op.add_column('auth_refresh_tokens',sa.Column('last_seen_at',sa.DateTime(timezone=True),nullable=True))
    op.execute("UPDATE auth_refresh_tokens SET session_id = 'legacy-' || id")
    op.execute('UPDATE auth_refresh_tokens SET last_seen_at = created_at')
    with op.batch_alter_table('auth_refresh_tokens') as batch:
        batch.alter_column('session_id',nullable=False)
        batch.alter_column('last_seen_at',nullable=False)
    op.create_index('ix_auth_refresh_tokens_session_id','auth_refresh_tokens',['session_id'])
def downgrade():
    op.drop_index('ix_auth_refresh_tokens_session_id',table_name='auth_refresh_tokens')
    with op.batch_alter_table('auth_refresh_tokens') as batch:
        batch.drop_column('last_seen_at');batch.drop_column('user_agent');batch.drop_column('ip_address');batch.drop_column('device_name');batch.drop_column('session_id')
