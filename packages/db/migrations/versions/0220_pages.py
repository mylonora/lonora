"""Pages (09 §9.7): the eight page tables, ported from Rakazo's page models; a version also
records the run that saved it.

New tables only; no release before this one reads or writes them."""

from alembic import op

revision = "0220_pages"
down_revision = "0219_computer_state_since"
branch_labels = None
depends_on = None

COLORS = "'blue','indigo','purple','pink','red','orange','yellow','green','teal','gray'"


def upgrade() -> None:
    op.execute(
        f"""CREATE TABLE ln_pages (
            id TEXT PRIMARY KEY,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            agent_id VARCHAR(36) REFERENCES ln_agents(id) ON DELETE SET NULL,
            group_id VARCHAR(36) REFERENCES ln_chat_groups(id) ON DELETE SET NULL,
            title VARCHAR(200) NOT NULL,
            icon TEXT,
            icon_color TEXT CHECK (icon_color IN ({COLORS})),
            visibility TEXT NOT NULL DEFAULT 'private'
                CHECK (visibility IN ('private','people','link')),
            share_token_hash TEXT UNIQUE,
            share_secret_id VARCHAR(36) UNIQUE REFERENCES ln_secrets(id) ON DELETE SET NULL,
            pinned_at TIMESTAMPTZ,
            current_version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )"""
    )
    op.execute("CREATE INDEX ln_pages_owner ON ln_pages (space_id, user_id, updated_at)")
    op.execute("CREATE INDEX ln_pages_agent ON ln_pages (agent_id)")
    op.execute("CREATE INDEX ln_pages_group ON ln_pages (group_id)")
    op.execute(
        """CREATE TABLE ln_page_versions (
            id TEXT PRIMARY KEY,
            page_id TEXT NOT NULL REFERENCES ln_pages(id) ON DELETE CASCADE,
            version INTEGER NOT NULL,
            title VARCHAR(200) NOT NULL,
            source TEXT NOT NULL,
            code TEXT NOT NULL,
            images JSONB,
            abilities TEXT[] NOT NULL DEFAULT '{}',
            run_id VARCHAR(36) REFERENCES ln_runs(id) ON DELETE SET NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (page_id, version)
        )"""
    )
    # The run that saved a version: its reply carries the page block (09 §9.4.3).
    op.execute("CREATE INDEX ln_page_versions_run ON ln_page_versions (run_id)")
    op.execute(
        """CREATE TABLE ln_page_images (
            id TEXT PRIMARY KEY,
            page_id TEXT NOT NULL REFERENCES ln_pages(id) ON DELETE CASCADE,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            hash TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            size INTEGER NOT NULL,
            storage_key TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (page_id, hash)
        )"""
    )
    op.execute(
        """CREATE TABLE ln_page_grants (
            id TEXT PRIMARY KEY,
            page_id TEXT NOT NULL REFERENCES ln_pages(id) ON DELETE CASCADE,
            recipient_email VARCHAR(254) NOT NULL,
            user_id VARCHAR(36) REFERENCES ln_users(id) ON DELETE CASCADE,
            bound BOOLEAN NOT NULL DEFAULT false,
            first_version INTEGER NOT NULL,
            UNIQUE (page_id, recipient_email)
        )"""
    )
    op.execute("CREATE INDEX ln_page_grants_user ON ln_page_grants (user_id, page_id)")
    op.execute(
        """CREATE TABLE ln_page_reader_states (
            id TEXT PRIMARY KEY,
            page_id TEXT NOT NULL REFERENCES ln_pages(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            "values" JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (page_id, user_id)
        )"""
    )
    op.execute(
        """CREATE TABLE ln_page_apps (
            id TEXT PRIMARY KEY,
            page_id TEXT NOT NULL REFERENCES ln_pages(id) ON DELETE CASCADE,
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            session_id TEXT,
            token_hash TEXT NOT NULL UNIQUE,
            abilities TEXT[] NOT NULL DEFAULT '{}',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_used_at TIMESTAMPTZ
        )"""
    )
    op.execute(
        """CREATE TABLE ln_page_comments (
            id TEXT PRIMARY KEY,
            page_id TEXT NOT NULL REFERENCES ln_pages(id) ON DELETE CASCADE,
            author_id VARCHAR(36) REFERENCES ln_users(id) ON DELETE SET NULL,
            version INTEGER NOT NULL,
            section VARCHAR(200) NOT NULL,
            section_occurrence INTEGER,
            body VARCHAR(4000) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolved_at TIMESTAMPTZ
        )"""
    )
    op.execute("CREATE INDEX ln_page_comments_page ON ln_page_comments (page_id, created_at, id)")
    op.execute(
        """CREATE TABLE ln_page_revision_requests (
            id TEXT PRIMARY KEY,
            comment_id TEXT NOT NULL REFERENCES ln_page_comments(id) ON DELETE CASCADE,
            retry_of TEXT UNIQUE REFERENCES ln_page_revision_requests(id) ON DELETE SET NULL,
            requester_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            consent_space_id VARCHAR(36),
            grant_id TEXT REFERENCES ln_page_grants(id) ON DELETE SET NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','ready','published','failed','cancelled')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            draft_source TEXT,
            draft_code TEXT,
            draft_abilities TEXT[],
            result_version INTEGER
        )"""
    )


def downgrade() -> None:
    for table in (
        "ln_page_revision_requests",
        "ln_page_comments",
        "ln_page_apps",
        "ln_page_reader_states",
        "ln_page_grants",
        "ln_page_images",
        "ln_page_versions",
        "ln_pages",
    ):
        op.drop_table(table)
