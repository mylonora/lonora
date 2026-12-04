"""Expand the routine and ticket schemas while v1 continues to use its existing records."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Connection

revision = "0209_autonomy"
down_revision = "0208_memory_skills"
branch_labels = None
depends_on = None

ROUTINE_COLUMNS = (
    "kind",
    "watch",
    "watch_state",
    "in_chat",
    "active",
    "ends_at",
    "pinned_model",
    "next_wake_at",
    "wake_nonce",
    "created_by",
    "created_by_user_id",
    "notify",
    "webhook_enabled",
    "account_failures",
    "failure_streak",
    "failure_cause",
    "failure_paused_at",
    "failure_paused",
    "resume_on_restore",
    "missed_at",
)
TICKET_COLUMNS = (
    "board_id",
    "number",
    "title",
    "description",
    "status",
    "priority",
    "assignee_agent_id",
    "created_by_agent_id",
    "created_by_user_id",
    "completed_at",
    "archived_at",
)


def backfill(connection: Connection) -> None:
    """Copy the v1 scheduler fields. v1 still needs its original thread association."""
    connection.execute(
        sa.text(
            """UPDATE ln_routines r SET
                next_wake_at = r.next_run_at, active = r.enabled, created_by = 'user',
                created_by_user_id = u.id, in_chat = (t.purpose = 'conversation')
            FROM ln_threads t, ln_users u
            WHERE r.kind = 'prompt' AND r.thread_id = t.id AND r.owner_id = u.id"""
        )
    )


def upgrade() -> None:
    for column in (
        sa.Column("kind", sa.String(8), nullable=False, server_default="prompt"),
        sa.Column("watch", postgresql.JSONB()),
        sa.Column("watch_state", postgresql.JSONB()),
        sa.Column("in_chat", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("active", sa.Boolean()),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("pinned_model", postgresql.JSONB()),
        sa.Column("next_wake_at", sa.DateTime(timezone=True)),
        sa.Column("wake_nonce", sa.Text()),
        sa.Column("created_by", sa.String(8)),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("ln_users.id")),
        sa.Column("notify", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("webhook_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("account_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failure_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failure_cause", sa.String(16)),
        sa.Column("failure_paused_at", sa.DateTime(timezone=True)),
        sa.Column("failure_paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("resume_on_restore", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("missed_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("ln_routines", column)
    op.alter_column("ln_routines", "thread_id", existing_type=sa.String(36), nullable=True)
    op.create_check_constraint("ln_routines_kind", "ln_routines", "kind IN ('prompt','watch')")
    op.create_check_constraint(
        "ln_routines_creator", "ln_routines", "created_by IN ('user','agent')"
    )
    op.create_index("ln_routines_active_wake", "ln_routines", ["active", "next_wake_at"])

    op.add_column("ln_boards", sa.Column("name", sa.String(80)))
    op.add_column("ln_boards", sa.Column("ticket_prefix", sa.String(16)))
    op.add_column("ln_boards", sa.Column("next_number", sa.Integer()))
    # Several historical boards can belong to a space. Uniqueness starts when a v2
    # board has been chosen during the cut-over backfill.
    op.create_index(
        "ln_boards_v2_space",
        "ln_boards",
        ["space_id"],
        unique=True,
        postgresql_where=sa.text("ticket_prefix IS NOT NULL"),
    )
    for column in (
        sa.Column("board_id", sa.String(36), sa.ForeignKey("ln_boards.id", ondelete="CASCADE")),
        sa.Column("number", sa.Integer()),
        sa.Column("title", sa.String(200)),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(8)),
        sa.Column("priority", sa.String(8)),
        sa.Column(
            "assignee_agent_id", sa.String(36), sa.ForeignKey("ln_agents.id", ondelete="SET NULL")
        ),
        sa.Column(
            "created_by_agent_id", sa.String(36), sa.ForeignKey("ln_agents.id", ondelete="SET NULL")
        ),
        sa.Column(
            "created_by_user_id", sa.String(36), sa.ForeignKey("ln_users.id", ondelete="SET NULL")
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("ln_tickets", column)
    op.create_check_constraint(
        "ln_tickets_status",
        "ln_tickets",
        "status IN ('todo','doing','review','blocked','done','closed')",
    )
    op.create_check_constraint(
        "ln_tickets_priority", "ln_tickets", "priority IN ('low','normal','high','urgent')"
    )
    op.create_unique_constraint("ln_tickets_board_number", "ln_tickets", ["board_id", "number"])
    op.create_index("ln_tickets_space_status", "ln_tickets", ["space_id", "status"])
    op.create_index("ln_tickets_board_status", "ln_tickets", ["board_id", "status"])
    op.execute(
        """CREATE TABLE ln_ticket_comments (
            id VARCHAR(36) PRIMARY KEY,
            ticket_id VARCHAR(36) NOT NULL REFERENCES ln_tickets(id) ON DELETE CASCADE,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            author_agent_id VARCHAR(36) REFERENCES ln_agents(id) ON DELETE SET NULL,
            author_user_id VARCHAR(36) REFERENCES ln_users(id) ON DELETE SET NULL,
            body TEXT NOT NULL CHECK (length(body) <= 10000),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )"""
    )
    op.create_index("ln_ticket_comments_time", "ln_ticket_comments", ["ticket_id", "created_at"])
    backfill(op.get_bind())


def downgrade() -> None:
    op.drop_table("ln_ticket_comments")
    for name in TICKET_COLUMNS:
        op.drop_column("ln_tickets", name)
    op.drop_index("ln_boards_v2_space", table_name="ln_boards")
    for name in ("next_number", "ticket_prefix", "name"):
        op.drop_column("ln_boards", name)
    op.alter_column("ln_routines", "thread_id", existing_type=sa.String(36), nullable=False)
    for name in ROUTINE_COLUMNS:
        op.drop_column("ln_routines", name)
