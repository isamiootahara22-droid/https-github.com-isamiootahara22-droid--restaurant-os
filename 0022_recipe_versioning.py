"""Immutable recipe/BOM versions, unit conversions and order snapshots."""
from alembic import op
import sqlalchemy as sa
revision='0022_recipe_versioning'
down_revision='0021_inter_branch_transfers'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('recipe_versions',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('branch_id',sa.Integer(),sa.ForeignKey('branches.id',ondelete='CASCADE'),nullable=False),
        sa.Column('recipe_id',sa.Integer(),sa.ForeignKey('recipes.id',ondelete='CASCADE'),nullable=False),
        sa.Column('version_number',sa.Integer(),nullable=False),
        sa.Column('status',sa.String(16),nullable=False,server_default='DRAFT'),
        sa.Column('effective_from',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column('published_at',sa.DateTime(timezone=True)),
        sa.Column('published_by_user_id',sa.Integer(),sa.ForeignKey('staff_users.id',ondelete='SET NULL')),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('recipe_id','version_number',name='uq_recipe_version_number'))
    op.create_index('ix_recipe_versions_tenant_id','recipe_versions',['tenant_id'])
    op.create_index('ix_recipe_versions_branch_id','recipe_versions',['branch_id'])
    op.create_index('ix_recipe_versions_recipe_id','recipe_versions',['recipe_id'])
    op.create_index('ix_recipe_versions_status','recipe_versions',['status'])
    op.create_index('ix_recipe_versions_effective','recipe_versions',['recipe_id','status','effective_from'])
    op.create_table('recipe_version_ingredients',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('recipe_version_id',sa.Integer(),sa.ForeignKey('recipe_versions.id',ondelete='CASCADE'),nullable=False),
        sa.Column('ingredient_id',sa.Integer(),sa.ForeignKey('ingredients.id'),nullable=False),
        sa.Column('quantity',sa.Numeric(18,6),nullable=False),
        sa.Column('unit',sa.String(24),nullable=False),
        sa.Column('quantity_base',sa.Numeric(18,6),nullable=False),
        sa.Column('base_unit',sa.String(24),nullable=False),
        sa.UniqueConstraint('recipe_version_id','ingredient_id',name='uq_recipe_version_ingredient'))
    op.create_index('ix_recipe_version_ingredients_recipe_version_id','recipe_version_ingredients',['recipe_version_id'])
    op.create_index('ix_recipe_version_ingredients_ingredient_id','recipe_version_ingredients',['ingredient_id'])
    op.create_table('unit_conversions',
        sa.Column('id',sa.Integer(),primary_key=True),
        sa.Column('tenant_id',sa.Integer(),sa.ForeignKey('tenants.id',ondelete='CASCADE'),nullable=False),
        sa.Column('ingredient_id',sa.Integer(),sa.ForeignKey('ingredients.id',ondelete='CASCADE'),nullable=False),
        sa.Column('from_unit',sa.String(24),nullable=False),
        sa.Column('to_unit',sa.String(24),nullable=False),
        sa.Column('factor',sa.Numeric(24,12),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('tenant_id','ingredient_id','from_unit','to_unit',name='uq_unit_conversion'))
    op.create_index('ix_unit_conversions_tenant_id','unit_conversions',['tenant_id'])
    op.create_index('ix_unit_conversions_ingredient_id','unit_conversions',['ingredient_id'])
    op.add_column('order_items',sa.Column('recipe_version_id',sa.Integer(),sa.ForeignKey('recipe_versions.id',ondelete='SET NULL'),nullable=True))
    op.add_column('order_items',sa.Column('recipe_snapshot',sa.JSON(),nullable=True))
    # Preserve every pre-existing recipe as its first published version in base units.
    bind=op.get_bind()
    recipes=bind.execute(sa.text('SELECT id, tenant_id, branch_id FROM recipes')).mappings().all()
    for recipe in recipes:
        version_id=bind.execute(sa.text("INSERT INTO recipe_versions (tenant_id, branch_id, recipe_id, version_number, status, effective_from, published_at, created_at) VALUES (:tenant_id,:branch_id,:recipe_id,1,'PUBLISHED',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP) RETURNING id"),dict(tenant_id=recipe['tenant_id'],branch_id=recipe['branch_id'],recipe_id=recipe['id'])).scalar_one()
        lines=bind.execute(sa.text('SELECT ri.ingredient_id, ri.quantity, i.base_unit FROM recipe_ingredients ri JOIN ingredients i ON i.id=ri.ingredient_id WHERE ri.recipe_id=:rid'),{'rid':recipe['id']}).mappings().all()
        for line in lines:
            bind.execute(sa.text('INSERT INTO recipe_version_ingredients (recipe_version_id,ingredient_id,quantity,unit,quantity_base,base_unit) VALUES (:vid,:iid,:qty,:unit,:qty,:unit)'),dict(vid=version_id,iid=line['ingredient_id'],qty=line['quantity'],unit=line['base_unit']))

def downgrade():
    op.drop_column('order_items','recipe_snapshot')
    op.drop_column('order_items','recipe_version_id')
    op.drop_table('unit_conversions')
    op.drop_table('recipe_version_ingredients')
    op.drop_table('recipe_versions')
