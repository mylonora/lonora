"""Store the owner's optional trading limits without changing live admission."""

from alembic import op

revision = "0206_trading_limits"
down_revision = "0205_approvals_effects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """CREATE TABLE ln_trading_limits (
            id VARCHAR(36) PRIMARY KEY,
            space_id VARCHAR(36) NOT NULL REFERENCES ln_spaces(id) ON DELETE CASCADE,
            trading_account_id VARCHAR(120) NOT NULL,
            max_lots_per_order NUMERIC(38,10) CHECK (max_lots_per_order > 0),
            max_open_lots NUMERIC(38,10) CHECK (max_open_lots > 0),
            max_daily_loss NUMERIC(38,10) CHECK (max_daily_loss > 0),
            allowed_symbols TEXT[],
            updated_by VARCHAR(36) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (space_id, trading_account_id)
        )"""
    )


def downgrade() -> None:
    op.drop_table("ln_trading_limits")
