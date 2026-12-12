"""Read memory revisions attributable to messages in a conversation."""

from alembic import op

revision = "0224_reply_memory"
down_revision = "0223_market_signals"
branch_labels = None
depends_on = None

_INDEX = "ln_memory_revisions_thread_run"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(f"""CREATE INDEX CONCURRENTLY IF NOT EXISTS {_INDEX}
            ON ln_memory_document_revisions (source_thread_id, source_run_id)
            WHERE source_thread_id IS NOT NULL AND source_run_id IS NOT NULL""")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {_INDEX}")
