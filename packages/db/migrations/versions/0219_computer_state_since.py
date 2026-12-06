"""When a computer entered its state (09 §5.4), so a boot or a sleep that lost its process is
found and recovered."""

import sqlalchemy as sa
from alembic import op

revision = "0219_computer_state_since"
down_revision = "0218_mcp_tools_hash"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ln_computers", sa.Column("state_since", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("ln_computers", "state_since")
