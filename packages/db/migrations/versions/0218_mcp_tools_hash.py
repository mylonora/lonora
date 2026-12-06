"""A server's revision bumps when its discovered tool schemas change (09 §2.4); the hash of
the last discovery is kept to notice that change."""

import sqlalchemy as sa
from alembic import op

revision = "0218_mcp_tools_hash"
down_revision = "0217_secret_scope_optional"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ln_mcp_servers", sa.Column("tools_sha256", sa.Text()))


def downgrade() -> None:
    op.drop_column("ln_mcp_servers", "tools_sha256")
