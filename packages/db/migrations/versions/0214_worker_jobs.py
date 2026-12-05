"""Index pending Worker jobs, which live as job:<key> rows in ln_effect_receipts."""

import sqlalchemy as sa
from alembic import op

revision = "0214_worker_jobs"
down_revision = "0213_event_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Pending jobs are few; settled ones are deleted, so the scan stays small next to
    # the receipts that keep growing.
    op.create_index(
        "ln_effect_receipts_pending_jobs",
        "ln_effect_receipts",
        ["key"],
        postgresql_where=sa.text("key LIKE 'job:%' AND result->>'state' IN ('queued', 'running')"),
    )


def downgrade() -> None:
    op.drop_index("ln_effect_receipts_pending_jobs", table_name="ln_effect_receipts")
