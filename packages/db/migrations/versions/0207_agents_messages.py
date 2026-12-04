"""Expand agents and the communication schema with the v1 projections intact."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Connection

revision = "0207_agents_messages"
down_revision = "0206_trading_limits"
branch_labels = None
depends_on = None

ROLE_CHECK = "ln_messages_role_check"
OLD_ROLES = "role IN ('user','assistant','system','tool')"
MESSAGE_COLUMNS = (
    "blocks",
    "tool_history",
    "run_id",
    "author_kind",
    "author_agent_id",
    "author_user_id",
    "automated",
    "call_id",
)


def backfill(connection: Connection) -> None:
    """Copy the v1 read projection and classify threads whose purpose is known."""
    connection.execute(
        sa.text(
            """INSERT INTO ln_thread_reads (thread_id, user_id, space_id, unread, last_read_seq)
            SELECT p.thread_id, s.owner_user_id, s.id, p.marked_unread, p.last_read_seq
            FROM ln_thread_prefs p JOIN ln_spaces s
                ON s.owner_user_id = p.owner_id AND s.kind = 'personal'
            ON CONFLICT (thread_id, user_id) DO UPDATE
                SET unread = EXCLUDED.unread, last_read_seq = EXCLUDED.last_read_seq"""
        )
    )
    connection.execute(
        sa.text(
            """UPDATE ln_threads SET kind = CASE WHEN group_id IS NOT NULL THEN 'group' ELSE 'chat' END
            WHERE kind IS NULL AND (group_id IS NOT NULL OR purpose = 'conversation')"""
        )
    )
    connection.execute(
        sa.text(
            """UPDATE ln_agents SET settings = jsonb_build_object(
                'daily_check_ins', true, 'notify_on_finish', true, 'fleet_management', true)
            WHERE settings = '{}'::jsonb"""
        )
    )


def upgrade() -> None:
    op.add_column(
        "ln_agents",
        sa.Column(
            "settings", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
    )
    op.add_column("ln_agents", sa.Column("archived_at", sa.DateTime(timezone=True)))
    op.add_column("ln_agents", sa.Column("spawn_key", sa.Text()))
    op.create_index(
        "ln_agents_space_spawn",
        "ln_agents",
        ["space_id", "spawn_key"],
        unique=True,
        postgresql_where=sa.text("spawn_key IS NOT NULL"),
    )
    op.drop_constraint("ln_agent_role", "ln_agents", type_="check")
    op.drop_constraint("ln_agent_template", "ln_agents", type_="check")
    op.add_column("ln_runs", sa.Column("prompt_version", sa.String(12)))  # UNRESOLVED(04#7)
    op.execute(
        """CREATE TABLE ln_agent_instruction_versions (
            id UUID PRIMARY KEY,
            agent_id VARCHAR(36) NOT NULL REFERENCES ln_agents(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            instructions TEXT NOT NULL,
            author TEXT NOT NULL CHECK (author IN ('user','agent')),
            reason VARCHAR(200),
            created_at TIMESTAMPTZ NOT NULL,
            UNIQUE (agent_id, version)
        )"""
    )

    for column in (
        sa.Column("blocks", postgresql.JSONB()),
        sa.Column("tool_history", sa.LargeBinary()),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("ln_runs.id", ondelete="SET NULL")),
        sa.Column("author_kind", sa.String(16)),
        sa.Column("author_agent_id", sa.String(36)),
        sa.Column("author_user_id", sa.String(36)),
        sa.Column("automated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("call_id", sa.String(100)),
    ):
        op.add_column("ln_messages", column)
    op.drop_constraint(ROLE_CHECK, "ln_messages", type_="check")
    op.create_check_constraint(
        ROLE_CHECK, "ln_messages", "role IN ('user','assistant','agent','system','tool')"
    )
    op.add_column("ln_threads", sa.Column("kind", sa.String(16)))
    op.add_column(
        "ln_threads",
        sa.Column("parent_run_id", sa.String(36), sa.ForeignKey("ln_runs.id", ondelete="SET NULL")),
    )
    op.create_check_constraint(
        "ln_threads_kind", "ln_threads", "kind IN ('chat','helper','group','routine')"
    )
    op.execute(
        """CREATE TABLE ln_thread_reads (
            thread_id VARCHAR(36) NOT NULL REFERENCES ln_threads(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            unread BOOLEAN NOT NULL DEFAULT false,
            last_read_seq INTEGER NOT NULL DEFAULT -1,
            snoozed_until TIMESTAMPTZ,
            PRIMARY KEY (thread_id, user_id)
        )"""
    )
    op.execute(
        """CREATE TABLE ln_pruned_message_nonces (
            thread_id VARCHAR(36) NOT NULL REFERENCES ln_threads(id) ON DELETE CASCADE,
            client_nonce VARCHAR(100) NOT NULL,
            pruned_at TIMESTAMPTZ NOT NULL,
            PRIMARY KEY (thread_id, client_nonce)
        )"""
    )
    op.execute(
        """CREATE TABLE ln_chat_groups (
            id VARCHAR(36) PRIMARY KEY,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id),
            name VARCHAR(80) NOT NULL,
            pinned BOOLEAN NOT NULL DEFAULT false,
            archived_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL
        )"""
    )
    op.execute(
        """CREATE TABLE ln_chat_group_members (
            group_id VARCHAR(36) NOT NULL REFERENCES ln_chat_groups(id) ON DELETE CASCADE,
            agent_id VARCHAR(36) NOT NULL REFERENCES ln_agents(id) ON DELETE CASCADE,
            PRIMARY KEY (group_id, agent_id)
        )"""
    )
    # Instruction versions, group membership and historic message content are imported at cut-over.
    backfill(op.get_bind())


def downgrade() -> None:
    op.drop_table("ln_chat_group_members")
    op.drop_table("ln_chat_groups")
    op.drop_table("ln_pruned_message_nonces")
    op.drop_table("ln_thread_reads")
    op.drop_column("ln_threads", "parent_run_id")
    op.drop_column("ln_threads", "kind")
    op.drop_constraint(ROLE_CHECK, "ln_messages", type_="check")
    op.create_check_constraint(ROLE_CHECK, "ln_messages", OLD_ROLES)
    for name in MESSAGE_COLUMNS:
        op.drop_column("ln_messages", name)
    op.drop_table("ln_agent_instruction_versions")
    op.drop_column("ln_runs", "prompt_version")
    op.create_check_constraint(
        "ln_agent_role",
        "ln_agents",
        "role IN ('personal','general','specialist','delegated','legacy')",
    )
    op.create_check_constraint(
        "ln_agent_template",
        "ln_agents",
        "template IS NULL OR template IN ('trading','general','research','supervisor')",
    )
    for name in ("spawn_key", "archived_at", "settings"):
        op.drop_column("ln_agents", name)
