"""v2 secrets carry `kind` and no v1 `scope` (09 §4.5): the column becomes optional.

v1 code filters by scope, so a row without one never reaches it; the v1 check and
UNIQUE(scope, name) both pass a NULL scope.
"""

from alembic import op

revision = "0217_secret_scope_optional"
down_revision = "0216_effect_annotations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("ln_secrets", "scope", nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM ln_secrets WHERE scope IS NULL")
    op.alter_column("ln_secrets", "scope", nullable=False)
