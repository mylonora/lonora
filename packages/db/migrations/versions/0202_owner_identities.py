"""The owner's other ways to sign in (VISION Amendment 8): a Google subject and a Telegram user id.

One row per way, at most one of each. An owner made on Lonora Cloud from a website account that
signed up with Google or Telegram has no password (``password_hash`` is ``none``). The downgrade
drops the table; such an owner then cannot sign in until a password is set.
"""

import sqlalchemy as sa
from alembic import op

revision = "0202_owner_identities"
down_revision = "0201_reply_language_tag"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ln_owner_identities",
        sa.Column(
            "owner_id",
            sa.String(36),
            sa.ForeignKey("ln_owners.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("provider", sa.String(16), primary_key=True),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("provider IN ('google','telegram')", name="ln_owner_identity_provider"),
    )


def downgrade() -> None:
    op.drop_table("ln_owner_identities")
