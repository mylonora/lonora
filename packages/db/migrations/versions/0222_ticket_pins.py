"""The outputs the owner pinned on a ticket, so his pins follow him across devices (tasks UI).

A new nullable column only; the previous release neither reads nor writes it."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0222_ticket_pins"
down_revision = "0221_ticket_origin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ln_tickets", sa.Column("pinned_outputs", postgresql.JSONB()))


def downgrade() -> None:
    op.drop_column("ln_tickets", "pinned_outputs")
