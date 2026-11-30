# Restaurant OS v4.2.0-dev — Recipe/BOM Versioning & Unit Conversion

## Included
- Existing recipe creation now creates immutable published version 1, preserving compatibility with the existing POS recipe stock deduction workflow.
- Recipe versions have monotonically increasing version numbers and `DRAFT` / `PUBLISHED` states. Drafts are created separately; publishing is a Manager/Admin action.
- Published versions cannot be edited or republished through the API. Future-effective versions can be scheduled; retroactive publication is rejected.
- New POS orders select the latest published recipe version effective at order time.
- Each order item stores `recipe_version_id` and a JSON recipe snapshot including version, ingredient quantities in base units, unit cost snapshots, and extended ingredient cost snapshot. Later recipe and cost changes do not rewrite the order record.
- Ingredient-specific unit conversions are owner-defined, immutable, tenant-scoped records. Conversion factors are explicit (`quantity × factor = target quantity`). Reverse lookup uses the reciprocal of an explicitly registered reverse conversion.
- Recipe version lines store both entered quantity/unit and normalized base quantity/unit. Missing conversions and duplicate ingredients are rejected; no density, pack-size, or cross-dimension assumptions are inferred.
- Existing recipe rows are backfilled as published version 1 during migration 0022.
- Existing POS order items are not retroactively reconstructed: their historical recipe snapshot fields remain null because the source data cannot prove which recipe version was used at that time.
- Unified React Inventory Control screen now includes authenticated recipe version creation, conversion registration, version history, and publishing actions.

## API
- `GET /api/v1/recipes?tenant_id=&branch_id=` — list recipes; branch-scoped users are restricted to their assigned branch.
- `GET /api/v1/ingredients?tenant_id=` — list active tenant ingredients and base units.
- `POST /api/v1/unit-conversions` — create an immutable conversion with `tenant_id`, `ingredient_id`, `from_unit`, `to_unit`, `factor` (Manager/Admin).
- `GET /api/v1/unit-conversions?tenant_id=&ingredient_id=` — list conversions.
- `POST /api/v1/recipes/{recipe_id}/versions` — create a draft with `tenant_id` and `ingredients` (`ingredient_id`, `quantity`, `unit`).
- `GET /api/v1/recipes/{recipe_id}/versions?tenant_id=` — list immutable version history.
- `POST /api/v1/recipes/{recipe_id}/versions/{version_id}/publish` — publish draft; optional `effective_from` ISO datetime (Manager/Admin).
- `POST /api/v1/orders` — resolves currently effective published recipe version and persists its immutable snapshot with the order item.

## Migration
- `0022_recipe_versioning` follows `0021_inter_branch_transfers`.
- Creates `recipe_versions`, `recipe_version_ingredients`, and `unit_conversions`.
- Adds `recipe_version_id` and `recipe_snapshot` to `order_items`.
- Backfills each existing recipe as a published first version using its current ingredient quantities in ingredient base units.

## Verification
- Backend API tests: 48 passed.
- Python compileall: passed.
- SQLAlchemy metadata creation and recipe/order workflows exercised on SQLite test database.
- Alembic migration graph and PostgreSQL migration execution require deployment environment verification.
- Full React production build requires frontend dependencies, which were not available in the current environment.

## Explicit limitations
- Conversion factors are ingredient-specific and manually supplied; the system does not infer densities, yield, trim loss, pack sizes, or equivalence between unrelated dimensions.
- Recipe yield, prep sub-recipes, production batches, cooking loss, allergens, nutrition, and actual production consumption are not implemented in this milestone.
- Recipe version effective dates use the API server clock; operational timezone configuration and approval scheduling UI remain future work.
- POS snapshots apply to new orders after this migration. Historical order items are not reconstructed from current recipe data.
- PostgreSQL row-lock behavior and multi-worker concurrency need deployment integration tests.
