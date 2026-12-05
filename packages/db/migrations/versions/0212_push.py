"""Expand push registration and per-member notification preferences."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision = "0212_push"
down_revision = "0211_tools_computer"
branch_labels = None
depends_on = None


def backfill(connection: Connection) -> None:
    connection.execute(
        sa.text(
            """INSERT INTO ln_notification_prefs (space_id, user_id)
            SELECT space_id, user_id FROM ln_space_members
            ON CONFLICT (space_id, user_id) DO NOTHING"""
        )
    )


def upgrade() -> None:
    # platform is already present; user_id was added by the tenancy expansion.
    op.add_column(
        "ln_push_devices",
        sa.Column("provider", sa.String(8), nullable=False, server_default="expo"),
    )
    op.create_check_constraint(
        "ln_push_devices_provider", "ln_push_devices", "provider IN ('expo','fcm')"
    )
    op.add_column("ln_push_devices", sa.Column("presentation", sa.String(32)))
    op.add_column("ln_push_devices", sa.Column("app_version", sa.String(100)))

    op.execute(
        """CREATE TABLE ln_notification_prefs (
            space_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(36) NOT NULL,
            finish BOOLEAN NOT NULL DEFAULT true,
            help BOOLEAN NOT NULL DEFAULT true,
            takeover BOOLEAN NOT NULL DEFAULT true,
            PRIMARY KEY (space_id, user_id),
            FOREIGN KEY (space_id, user_id) REFERENCES ln_space_members (space_id, user_id)
                ON DELETE CASCADE
        )"""
    )
    op.execute(
        """CREATE TABLE ln_space_settings (
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            key TEXT NOT NULL,
            value JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (space_id, key)
        )"""
    )
    op.execute(
        """CREATE TABLE ln_user_settings (
            user_id VARCHAR(36) NOT NULL REFERENCES ln_users(id) ON DELETE CASCADE,
            key TEXT NOT NULL,
            value JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (user_id, key)
        )"""
    )
    backfill(op.get_bind())


def downgrade() -> None:
    op.drop_table("ln_user_settings")
    op.drop_table("ln_space_settings")
    op.drop_table("ln_notification_prefs")
    for name in ("app_version", "presentation", "provider"):
        op.drop_column("ln_push_devices", name)
