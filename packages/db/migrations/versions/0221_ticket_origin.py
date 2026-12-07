"""The conversation and run a ticket was added from, so the app shows its strip under that
reply (tasks UI §5).

New nullable columns only; the previous release neither reads nor writes them."""

import sqlalchemy as sa
from alembic import op

revision = "0221_ticket_origin"
down_revision = "0220_pages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ln_tickets",
        sa.Column(
            "origin_thread_id",
            sa.String(36),
            sa.ForeignKey("ln_threads.id", ondelete="SET NULL"),
        ),
    )
    op.add_column(
        "ln_tickets",
        # No foreign key: the strip only matches it against messages' run ids.
        sa.Column("origin_run_id", sa.String(36)),
    )


def downgrade() -> None:
    op.drop_column("ln_tickets", "origin_run_id")
    op.drop_column("ln_tickets", "origin_thread_id")
