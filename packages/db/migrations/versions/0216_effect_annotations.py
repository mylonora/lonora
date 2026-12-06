"""Keep what a handler derived for a recorded effect, such as its trade operation ids."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0216_effect_annotations"
down_revision = "0215_effect_card_facts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ln_external_effects", sa.Column("annotations", postgresql.JSONB(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("ln_external_effects", "annotations")
