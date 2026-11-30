"""persistent login throttling buckets"""
from alembic import op
import sqlalchemy as sa
revision='0008_auth_security'; down_revision='0007_audit_events'; branch_labels=None; depends_on=None
def upgrade():
    op.create_table('auth_rate_limit_buckets',sa.Column('id',sa.Integer(),primary_key=True),sa.Column('key_hash',sa.String(64),nullable=False,unique=True),sa.Column('window_started_at',sa.DateTime(timezone=True),nullable=False),sa.Column('attempts',sa.Integer(),nullable=False,server_default='0'),sa.Column('blocked_until',sa.DateTime(timezone=True),nullable=True),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_auth_rate_limit_buckets_key_hash','auth_rate_limit_buckets',['key_hash'],unique=True)
def downgrade():
    op.drop_index('ix_auth_rate_limit_buckets_key_hash',table_name='auth_rate_limit_buckets')
    op.drop_table('auth_rate_limit_buckets')
