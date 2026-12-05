# Derived from Rakazo (Apache-2.0): packages/db/prisma/schema.prisma
"""Expand per-agent computers, artifact metadata and scoped integrations."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Connection

revision = "0211_tools_computer"
down_revision = "0210_billing"
branch_labels = None
depends_on = None

SECRET_COLUMNS = ("agent_id", "kind", "origin", "auth", "cipher_version")
ARTIFACT_COLUMNS = (
    "user_id",
    "group_id",
    "run_id",
    "name",
    "description",
    "mime_type",
    "size",
    "hash",
    "storage_key",
    "root_artifact_id",
    "client_nonce",
)


def backfill(connection: Connection) -> None:
    """Create stopped computers and empty homes. No container or secret is opened."""
    connection.execute(
        sa.text(
            """UPDATE ln_secrets SET kind = CASE WHEN scope='workspace' THEN 'command_variable'
                ELSE scope END WHERE kind IS NULL"""
        )
    )
    connection.execute(
        sa.text(
            """INSERT INTO ln_computers (id, space_id, agent_id, kind, home_key)
            SELECT gen_random_uuid()::text, space_id, id, 'docker', id
            FROM ln_agents WHERE space_id IS NOT NULL ON CONFLICT (agent_id) DO NOTHING"""
        )
    )
    connection.execute(
        sa.text(
            """INSERT INTO ln_agent_homes (space_id, agent_id, user_id, storage_id)
            SELECT a.space_id, a.id, s.owner_user_id, gen_random_uuid()::text
            FROM ln_agents a JOIN ln_spaces s ON s.id = a.space_id
            ON CONFLICT (agent_id) DO NOTHING"""
        )
    )


def upgrade() -> None:
    op.add_column(
        "ln_secrets",
        sa.Column("agent_id", sa.String(36), sa.ForeignKey("ln_agents.id", ondelete="CASCADE")),
    )
    op.add_column("ln_secrets", sa.Column("kind", sa.String(24)))
    op.add_column("ln_secrets", sa.Column("origin", sa.Text()))
    op.add_column("ln_secrets", sa.Column("auth", postgresql.JSONB()))
    op.add_column(
        "ln_secrets", sa.Column("cipher_version", sa.Integer(), nullable=False, server_default="1")
    )
    op.create_check_constraint(
        "ln_secrets_kind",
        "ln_secrets",
        "kind IN ('broker','provider','integration','command_variable','api_key','mcp_header','mcp_oauth','page_share')",
    )
    op.execute(
        """CREATE UNIQUE INDEX ln_secrets_v2_name
            ON ln_secrets (space_id, agent_id, kind, name) NULLS NOT DISTINCT
            WHERE space_id IS NOT NULL AND kind IS NOT NULL"""
    )
    op.execute(
        """CREATE TABLE ln_mcp_servers (
            id TEXT PRIMARY KEY,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            slug TEXT NOT NULL,
            name TEXT NOT NULL,
            transport TEXT NOT NULL,
            endpoint TEXT,
            headers JSONB NOT NULL DEFAULT '[]'::jsonb,
            secret_id VARCHAR(36) REFERENCES ln_secrets(id) ON DELETE SET NULL,
            enabled BOOLEAN NOT NULL DEFAULT true,
            verbatim_results BOOLEAN NOT NULL DEFAULT false,
            revision INTEGER NOT NULL DEFAULT 1,
            health_status TEXT NOT NULL DEFAULT 'unknown',
            health_checked_at TIMESTAMPTZ,
            health_error TEXT,
            all_agents BOOLEAN NOT NULL DEFAULT false,
            UNIQUE (space_id, user_id, slug)
        )"""
    )
    op.execute(
        """CREATE TABLE ln_agent_mcp_servers (
            agent_id VARCHAR(36) NOT NULL REFERENCES ln_agents(id) ON DELETE CASCADE,
            server_id TEXT NOT NULL REFERENCES ln_mcp_servers(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            allow_all_tools BOOLEAN NOT NULL DEFAULT true,
            allowed_tools JSONB NOT NULL DEFAULT '[]'::jsonb,
            PRIMARY KEY (agent_id, server_id, user_id)
        )"""
    )
    op.execute(
        """CREATE TABLE ln_mcp_oauth_sessions (
            id TEXT PRIMARY KEY,
            server_id TEXT NOT NULL REFERENCES ln_mcp_servers(id) ON DELETE CASCADE,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            agent_id VARCHAR(36) REFERENCES ln_agents(id) ON DELETE CASCADE,
            endpoint TEXT NOT NULL,
            redirect_uri TEXT NOT NULL,
            oauth_ciphertext TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL
        )"""
    )
    op.create_index("ln_mcp_oauth_sessions_expiry", "ln_mcp_oauth_sessions", ["expires_at"])
    op.execute(
        """CREATE TABLE ln_connections (
            id TEXT PRIMARY KEY,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            connector_id TEXT NOT NULL,
            provider TEXT NOT NULL,
            display_name TEXT NOT NULL,
            status TEXT NOT NULL,
            secret_id VARCHAR(36) REFERENCES ln_secrets(id) ON DELETE SET NULL,
            provider_ref TEXT,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )"""
    )
    op.create_index(
        "ln_connections_connector", "ln_connections", ["space_id", "user_id", "connector_id"]
    )
    op.execute(
        """CREATE TABLE ln_computers (
            id TEXT PRIMARY KEY,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            agent_id VARCHAR(36) NOT NULL UNIQUE REFERENCES ln_agents(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('docker','none')),
            provider_ref TEXT,
            state TEXT NOT NULL DEFAULT 'stopped' CHECK (
                state IN ('stopped','booting','running','suspending','suspended','error','quarantined')
            ),
            running_since TIMESTAMPTZ,
            last_used_at TIMESTAMPTZ,
            home_key TEXT UNIQUE,
            restore_pending BOOLEAN NOT NULL DEFAULT false,
            size TEXT,
            error TEXT,
            quarantined_at TIMESTAMPTZ,
            recoveries JSONB,
            maintenance_id TEXT
        )"""
    )
    op.execute(
        """CREATE TABLE ln_computer_execution_leases (
            computer_id TEXT NOT NULL REFERENCES ln_computers(id) ON DELETE CASCADE,
            agent_id VARCHAR(36) NOT NULL REFERENCES ln_agents(id) ON DELETE CASCADE,
            run_id VARCHAR(36) NOT NULL REFERENCES ln_runs(id) ON DELETE CASCADE,
            fence INTEGER NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL,
            PRIMARY KEY (computer_id, agent_id)
        )"""
    )
    op.create_index("ln_computer_leases_expiry", "ln_computer_execution_leases", ["expires_at"])
    op.execute(
        """CREATE TABLE ln_agent_homes (
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            agent_id VARCHAR(36) PRIMARY KEY REFERENCES ln_agents(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            storage_id TEXT NOT NULL UNIQUE,
            revision TEXT NOT NULL DEFAULT 'empty',
            revision_at TIMESTAMPTZ,
            bytes BIGINT
        )"""
    )

    for column in (
        sa.Column("user_id", sa.String(36), sa.ForeignKey("ln_users.id")),
        sa.Column(
            "group_id", sa.String(36), sa.ForeignKey("ln_chat_groups.id", ondelete="SET NULL")
        ),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("ln_runs.id", ondelete="SET NULL")),
        sa.Column("name", sa.Text()),
        sa.Column("description", sa.Text()),
        sa.Column("mime_type", sa.Text()),
        sa.Column("size", sa.BigInteger()),
        sa.Column("hash", sa.String(64)),
        sa.Column("storage_key", sa.Text()),
        sa.Column("root_artifact_id", sa.String(36), sa.ForeignKey("ln_artifacts.id")),
        sa.Column("client_nonce", sa.Text()),
    ):
        op.add_column("ln_artifacts", column)
    op.create_unique_constraint(
        "ln_artifacts_user_nonce", "ln_artifacts", ["space_id", "user_id", "client_nonce"]
    )
    op.create_index("ln_artifacts_space_agent", "ln_artifacts", ["space_id", "agent_id"])
    backfill(op.get_bind())


def downgrade() -> None:
    op.drop_index("ln_artifacts_space_agent", table_name="ln_artifacts")
    for name in ARTIFACT_COLUMNS:
        op.drop_column("ln_artifacts", name)
    for table in (
        "ln_agent_homes",
        "ln_computer_execution_leases",
        "ln_computers",
        "ln_connections",
        "ln_mcp_oauth_sessions",
        "ln_agent_mcp_servers",
        "ln_mcp_servers",
    ):
        op.drop_table(table)
    for name in SECRET_COLUMNS:
        op.drop_column("ln_secrets", name)
