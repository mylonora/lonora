"""Add scoped approval settings and a ledger for v2 consequential calls."""

import sqlalchemy as sa
from alembic import op

revision = "0205_approvals_effects"
down_revision = "0204_run_orchestration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ln_spaces", sa.Column("approval_auto", sa.Boolean()))
    op.add_column("ln_spaces", sa.Column("approval_never", sa.Boolean()))
    op.execute(
        """CREATE TABLE ln_action_approval_rules (
            id TEXT PRIMARY KEY,
            scope TEXT NOT NULL CHECK (scope IN ('user','space')),
            user_id TEXT REFERENCES ln_users(id) ON DELETE CASCADE,
            space_id TEXT REFERENCES ln_spaces(id) ON DELETE CASCADE,
            effect TEXT NOT NULL CHECK (effect IN ('always_allow','require_approval','deny')),
            match_kind TEXT NOT NULL CHECK (
                match_kind IN ('tool','connector','category','site','connection_tool')
            ),
            match_value TEXT NOT NULL CHECK (length(match_value) BETWEEN 1 AND 2000),
            created_by TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK ((scope='user' AND user_id IS NOT NULL AND space_id IS NULL)
                OR (scope='space' AND space_id IS NOT NULL AND user_id IS NULL))
        )"""
    )
    op.execute(
        """CREATE UNIQUE INDEX ln_action_approval_rules_target
            ON ln_action_approval_rules
            (scope, coalesce(user_id, space_id), match_kind, lower(match_value))"""
    )
    op.execute(
        """CREATE TABLE ln_action_auto_review_prefs (
            id TEXT PRIMARY KEY,
            scope TEXT NOT NULL CHECK (scope IN ('user','space')),
            user_id TEXT REFERENCES ln_users(id) ON DELETE CASCADE,
            space_id TEXT REFERENCES ln_spaces(id) ON DELETE CASCADE,
            enabled BOOLEAN NOT NULL,
            skip_approvals BOOLEAN NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE NULLS NOT DISTINCT (scope, user_id, space_id),
            CHECK ((scope='user' AND user_id IS NOT NULL AND space_id IS NULL)
                OR (scope='space' AND space_id IS NOT NULL AND user_id IS NULL))
        )"""
    )
    op.execute(
        """CREATE TABLE ln_external_effects (
            id TEXT PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            run_id TEXT NOT NULL REFERENCES ln_runs(id) ON DELETE CASCADE,
            space_id TEXT NOT NULL,
            tool TEXT NOT NULL,
            connector TEXT NOT NULL,
            args_hash TEXT NOT NULL,
            occurrence INTEGER NOT NULL DEFAULT 0,
            state TEXT NOT NULL CHECK (
                state IN ('intended','approved','denied','executing','completed','uncertain')
            ),
            claimed_fence INTEGER,
            approval_source TEXT CHECK (approval_source IN ('rule','mode','checker','person')),
            request JSONB NOT NULL,
            batch_actions JSONB,
            result JSONB,
            review_decision TEXT CHECK (review_decision IN ('pass','ask','error')),
            review_reason TEXT,
            review_model TEXT,
            approval_message_id TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )"""
    )
    op.create_index("ln_external_effects_run", "ln_external_effects", ["run_id", "state"])
    # The tables start empty. Legacy grants and trade cards confer no v2 authority.


def downgrade() -> None:
    op.drop_table("ln_external_effects")
    op.drop_table("ln_action_auto_review_prefs")
    op.drop_table("ln_action_approval_rules")
    op.drop_column("ln_spaces", "approval_never")
    op.drop_column("ln_spaces", "approval_auto")
