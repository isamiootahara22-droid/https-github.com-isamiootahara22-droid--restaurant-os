"""Cashier shifts and cash movements."""
from alembic import op
import sqlalchemy as sa
revision='0005_cash_management'; down_revision='0004_idempotency'; branch_labels=None; depends_on=None
def upgrade():
    op.create_table('cashier_shifts',
      sa.Column('id',sa.Integer(),primary_key=True),
      sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id'),nullable=False),
      sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),
      sa.Column('cashier_ref',sa.String(80),nullable=False),
      sa.Column('cashier_name',sa.String(160),nullable=False),
      sa.Column('status',sa.String(16),nullable=False),
      sa.Column('opening_cash',sa.Numeric(12,2),nullable=False),
      sa.Column('expected_cash',sa.Numeric(12,2)),
      sa.Column('counted_cash',sa.Numeric(12,2)),
      sa.Column('variance',sa.Numeric(12,2)),
      sa.Column('opened_at',sa.DateTime(timezone=True),nullable=False),
      sa.Column('closed_at',sa.DateTime(timezone=True)))
    op.create_index('ix_cashier_shifts_tenant_id','cashier_shifts',['tenant_id'])
    op.create_index('ix_cashier_shifts_branch_id','cashier_shifts',['branch_id'])
    op.create_index('ix_cashier_shifts_status','cashier_shifts',['status'])
    op.create_index('uq_cashier_shift_open_branch_cashier','cashier_shifts',['tenant_id','branch_id','cashier_ref'],unique=True,postgresql_where=sa.text("status = 'OPEN'"),sqlite_where=sa.text("status = 'OPEN'"))
    op.create_table('cash_movements',
      sa.Column('id',sa.Integer(),primary_key=True),
      sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id'),nullable=False),
      sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id'),nullable=False),
      sa.Column('shift_id',sa.Integer(),sa.ForeignKey('cashier_shifts.id',ondelete='CASCADE'),nullable=False),
      sa.Column('movement_type',sa.String(16),nullable=False),
      sa.Column('amount',sa.Numeric(12,2),nullable=False),
      sa.Column('reason',sa.String(240),nullable=False),
      sa.Column('idempotency_key',sa.String(128),nullable=False),
      sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
      sa.UniqueConstraint('shift_id','idempotency_key',name='uq_cash_movement_shift_key'))
    op.create_index('ix_cash_movements_tenant_id','cash_movements',['tenant_id'])
    op.create_index('ix_cash_movements_branch_id','cash_movements',['branch_id'])
    op.create_index('ix_cash_movements_shift_id','cash_movements',['shift_id'])
    with op.batch_alter_table('payments') as batch:
        batch.add_column(sa.Column('shift_id',sa.Integer(),nullable=True))
        batch.create_foreign_key('fk_payments_shift_id_cashier_shifts','cashier_shifts',['shift_id'],['id'])
        batch.create_index('ix_payments_shift_id',['shift_id'])
def downgrade():
    with op.batch_alter_table('payments') as batch:
        batch.drop_index('ix_payments_shift_id')
        batch.drop_constraint('fk_payments_shift_id_cashier_shifts',type_='foreignkey')
        batch.drop_column('shift_id')
    op.drop_index('ix_cash_movements_shift_id',table_name='cash_movements')
    op.drop_index('ix_cash_movements_branch_id',table_name='cash_movements')
    op.drop_index('ix_cash_movements_tenant_id',table_name='cash_movements')
    op.drop_table('cash_movements')
    op.drop_index('uq_cashier_shift_open_branch_cashier',table_name='cashier_shifts')
    op.drop_index('ix_cashier_shifts_status',table_name='cashier_shifts')
    op.drop_index('ix_cashier_shifts_branch_id',table_name='cashier_shifts')
    op.drop_index('ix_cashier_shifts_tenant_id',table_name='cashier_shifts')
    op.drop_table('cashier_shifts')