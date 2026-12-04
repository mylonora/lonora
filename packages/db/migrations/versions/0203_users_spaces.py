"""Expand tenancy in each installation and copy its existing owner and identity data."""

import sqlalchemy as sa
from alembic import op
from lonora_session.idempotency import stable_id
from sqlalchemy.engine import Connection

revision = "0203_users_spaces"
down_revision = "0202_owner_identities"
branch_labels = None
depends_on = None

# Include children scoped by their parent and shared effect receipts. Installation
# settings, worker heartbeats and retired audit tables retain their existing layouts.
SPACE_TABLES = (
    "ln_account_authorities",
    "ln_agent_cli_tokens",
    "ln_agent_delivery_rules",
    "ln_agent_goals",
    "ln_agent_tool_usage",
    "ln_agents",
    "ln_analytical_workspaces",
    "ln_app_opens",
    "ln_artifacts",
    "ln_attention",
    "ln_boards",
    "ln_broker_deals",
    "ln_broker_relay",
    "ln_broker_sessions",
    "ln_chat_list_members",
    "ln_chat_lists",
    "ln_closed_trade_cursors",
    "ln_closed_trades",
    "ln_cloud_charts",
    "ln_collaboration_sessions",
    "ln_device_challenges",
    "ln_device_credentials",
    "ln_economic_calendar",
    "ln_effect_receipts",
    "ln_events",
    "ln_execution_receipts",
    "ln_groups",
    "ln_integrations",
    "ln_item_failures",
    "ln_knowledge_links",
    "ln_market_snapshots",
    "ln_market_wake_receipts",
    "ln_market_watches",
    "ln_mcp_connections",
    "ln_memory",
    "ln_memory_revisions",
    "ln_message_reactions",
    "ln_messages",
    "ln_morning_briefs",
    "ln_owner_actions",
    "ln_owner_identities",
    "ln_owner_profile",
    "ln_owner_signals",
    "ln_peer_messages",
    "ln_push_devices",
    "ln_routines",
    "ln_runs",
    "ln_scratchpad",
    "ln_secrets",
    "ln_semantic_memory",
    "ln_sessions",
    "ln_skill_package_files",
    "ln_skill_versions",
    "ln_skills",
    "ln_steering",
    "ln_super_bot_requests",
    "ln_supervision_holds",
    "ln_thread_prefs",
    "ln_threads",
    "ln_tickets",
    "ln_trade_approvals",
    "ln_trading_accounts",
    "ln_trading_journal",
    "ln_trading_opportunities",
    "ln_trusted_sources",
    "ln_usage",
    "ln_voice",
    "ln_workspace_given",
    "ln_workspace_processes",
    "ln_workspace_running",
    "ln_workspace_stops",
)
USER_TABLES = (
    "ln_app_opens",
    "ln_chat_list_members",
    "ln_chat_lists",
    "ln_device_challenges",
    "ln_device_credentials",
    "ln_owner_actions",
    "ln_owner_identities",
    "ln_owner_profile",
    "ln_owner_signals",
    "ln_push_devices",
    "ln_runs",
    "ln_sessions",
    "ln_thread_prefs",
)


def backfill(connection: Connection) -> None:
    """Repeat after draining v1 writes and before turning on v2."""
    owner_id = connection.execute(sa.text("SELECT id FROM ln_owners")).scalar_one_or_none()
    if owner_id is None:
        return
    ids = {"owner": owner_id, "space": stable_id("space", owner_id)}
    connection.execute(
        sa.text(
            """INSERT INTO ln_users (id, email, name, password_hash, locale, timezone, created_at)
            SELECT o.id, o.email, COALESCE(p.name, ''), o.password_hash,
                COALESCE(p.reply_language, NULLIF(s.payload->>'locale', ''), 'ar'),
                COALESCE(NULLIF(s.payload->>'timezone', ''), 'UTC'), o.created_at
            FROM ln_owners o
            LEFT JOIN ln_owner_profile p ON p.owner_id = o.id
            LEFT JOIN ln_settings s ON s.key = 'attention-policy:' || o.id
            WHERE o.id = :owner
            ON CONFLICT (id) DO UPDATE SET
                email = EXCLUDED.email, name = EXCLUDED.name, password_hash = EXCLUDED.password_hash,
                locale = EXCLUDED.locale, timezone = EXCLUDED.timezone"""
        ),
        ids,
    )
    connection.execute(
        sa.text(
            """INSERT INTO ln_spaces (id, name, kind, owner_user_id, created_at)
            SELECT :space, 'Personal', 'personal', id, created_at
            FROM ln_users WHERE id = :owner
            ON CONFLICT (id) DO NOTHING"""
        ),
        ids,
    )
    connection.execute(
        sa.text(
            """INSERT INTO ln_space_members (space_id, user_id, role)
            VALUES (:space, :owner, 'owner')
            ON CONFLICT (space_id, user_id) DO NOTHING"""
        ),
        ids,
    )
    connection.execute(
        sa.text(
            """INSERT INTO ln_user_identities (user_id, provider, subject, created_at)
            SELECT owner_id, provider, subject, created_at
            FROM ln_owner_identities WHERE owner_id = :owner
            ON CONFLICT (user_id, provider) DO UPDATE SET
              subject = EXCLUDED.subject, created_at = EXCLUDED.created_at"""
        ),
        ids,
    )
    # A sign-in identity may have been disconnected between the initial copy and cut-over.
    connection.execute(
        sa.text(
            """DELETE FROM ln_user_identities i WHERE i.user_id = :owner AND NOT EXISTS (
                SELECT 1 FROM ln_owner_identities o
                WHERE o.owner_id = i.user_id AND o.provider = i.provider
            )"""
        ),
        ids,
    )
    for table in SPACE_TABLES:
        connection.execute(
            sa.text(f"UPDATE {table} SET space_id = :space WHERE space_id IS NULL"), ids
        )
    for table in USER_TABLES:
        connection.execute(
            sa.text(f"UPDATE {table} SET user_id = :owner WHERE user_id IS NULL"), ids
        )


def upgrade() -> None:
    op.create_table(
        "ln_users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("password_hash", sa.String(512), nullable=True),
        sa.Column("locale", sa.String(35), server_default="ar", nullable=False),
        sa.Column("timezone", sa.String(80), server_default="UTC", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "ln_spaces",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("ln_users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('personal', 'shared')", name="ln_spaces_kind"),
    )
    op.create_index(
        "ln_spaces_personal_owner",
        "ln_spaces",
        ["owner_user_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'personal'"),
    )
    op.create_table(
        "ln_space_members",
        sa.Column("space_id", sa.String(36), sa.ForeignKey("ln_spaces.id"), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("ln_users.id"), primary_key=True),
        sa.Column("role", sa.String(8), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'member')", name="ln_space_members_role"),
    )
    op.create_table(
        "ln_user_identities",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("ln_users.id"), primary_key=True),
        sa.Column("provider", sa.String(16), primary_key=True),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("provider IN ('google', 'telegram')", name="ln_user_identity_provider"),
        sa.UniqueConstraint("provider", "subject", name="ln_user_identity_subject"),
    )
    # Nullable for the still-running v1 writers. The contract migration makes them required.
    for table in SPACE_TABLES:
        op.add_column(
            table,
            sa.Column("space_id", sa.String(36), sa.ForeignKey("ln_spaces.id"), nullable=True),
        )
    for table in USER_TABLES:
        op.add_column(
            table, sa.Column("user_id", sa.String(36), sa.ForeignKey("ln_users.id"), nullable=True)
        )
    backfill(op.get_bind())


def downgrade() -> None:
    for table in reversed(USER_TABLES):
        op.drop_column(table, "user_id")
    for table in reversed(SPACE_TABLES):
        op.drop_column(table, "space_id")
    op.drop_table("ln_user_identities")
    op.drop_table("ln_space_members")
    op.drop_table("ln_spaces")
    op.drop_table("ln_users")
