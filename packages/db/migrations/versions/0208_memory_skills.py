"""Add revisioned memory, skills, a scratchpad and full-text history lookup."""

import sqlalchemy as sa
from alembic import op

revision = "0208_memory_skills"
down_revision = "0207_agents_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Build outside the table transaction first. Retry repairs only an incomplete index.
    with op.get_context().autocommit_block():
        if not op.get_context().as_sql:
            valid = op.get_bind().scalar(
                sa.text(
                    """SELECT indisvalid AND indisready FROM pg_index
                    WHERE indexrelid = to_regclass('ln_messages_search')"""
                )
            )
            if valid is False:
                op.execute("DROP INDEX CONCURRENTLY IF EXISTS ln_messages_search")
        op.execute(
            """CREATE INDEX CONCURRENTLY IF NOT EXISTS ln_messages_search
            ON ln_messages USING gin (to_tsvector('simple', coalesce(content, '')))"""
        )
    op.execute(
        """CREATE TABLE ln_memory_documents (
            id VARCHAR(36) PRIMARY KEY,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            scope VARCHAR(8) NOT NULL CHECK (scope IN ('bot','shared')),
            agent_id VARCHAR(36) REFERENCES ln_agents(id) ON DELETE CASCADE,
            path VARCHAR(160) NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ln_memory_documents_scope_agent CHECK ((scope='bot') = (agent_id IS NOT NULL))
        )"""
    )
    op.execute(
        """CREATE UNIQUE INDEX ln_memory_documents_key
            ON ln_memory_documents (space_id, scope, agent_id, path) NULLS NOT DISTINCT"""
    )
    op.execute(
        """CREATE INDEX ln_memory_documents_read
            ON ln_memory_documents (space_id, scope, agent_id, updated_at DESC)"""
    )
    op.execute(
        """CREATE TABLE ln_memory_document_revisions (
            id VARCHAR(36) PRIMARY KEY,
            document_id VARCHAR(36) NOT NULL REFERENCES ln_memory_documents(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            content TEXT NOT NULL,
            source_run_id VARCHAR(36),
            source_thread_id VARCHAR(36),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (document_id, version)
        )"""
    )
    op.execute(
        """CREATE TABLE ln_agent_skills (
            id VARCHAR(36) PRIMARY KEY,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            space_id VARCHAR(36) REFERENCES ln_spaces(id) ON DELETE CASCADE,
            all_spaces BOOLEAN NOT NULL DEFAULT false,
            name VARCHAR(80) NOT NULL,
            description VARCHAR(2000) NOT NULL,
            content TEXT NOT NULL CHECK (length(content) <= 100000),
            files JSONB,
            source VARCHAR(8) NOT NULL DEFAULT 'user' CHECK (source IN ('user','plugin')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )"""
    )
    op.execute(
        """CREATE UNIQUE INDEX ln_agent_skills_name
            ON ln_agent_skills (user_id, space_id, lower(name)) NULLS NOT DISTINCT"""
    )
    op.execute(
        """CREATE TABLE ln_scratchpad_items (
            id VARCHAR(36) PRIMARY KEY,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            agent_id VARCHAR(36) NOT NULL REFERENCES ln_agents(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            title VARCHAR(200) NOT NULL,
            status VARCHAR(8) NOT NULL CHECK (status IN ('open','parked','done')),
            notes TEXT NOT NULL DEFAULT '' CHECK (length(notes) <= 4000),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )"""
    )


def downgrade() -> None:
    # Keep the downgrade atomic if a later revision refuses to discard owner data.
    op.execute("DROP INDEX IF EXISTS ln_messages_search")
    op.drop_table("ln_scratchpad_items")
    op.drop_table("ln_agent_skills")
    op.drop_table("ln_memory_document_revisions")
    op.drop_table("ln_memory_documents")
