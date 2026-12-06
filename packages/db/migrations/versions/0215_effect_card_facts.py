"""Keep what an approval card showed (quote, tickets) beside its effect, for the door."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0215_effect_card_facts"
down_revision = "0214_worker_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ln_external_effects", sa.Column("approval_facts", postgresql.JSONB(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("ln_external_effects", "approval_facts")
