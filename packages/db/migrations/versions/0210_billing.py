"""Expand the installation billing ledger and singleton state."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision = "0210_billing"
down_revision = "0209_autonomy"
branch_labels = None
depends_on = None


def backfill(connection: Connection) -> None:
    """Create missing singletons. Billing config and credit arrive through sync."""
    connection.execute(
        sa.text(
            "INSERT INTO ln_credit_accounts (id) VALUES ('customer') ON CONFLICT (id) DO NOTHING"
        )
    )
    connection.execute(
        sa.text("INSERT INTO ln_subscription (id) VALUES ('customer') ON CONFLICT (id) DO NOTHING")
    )


def upgrade() -> None:
    op.execute(
        """CREATE TABLE ln_credit_accounts (
            id                text        PRIMARY KEY DEFAULT 'customer' CHECK (id = 'customer'),
            balance_micros    bigint      NOT NULL DEFAULT 0,

            held_micros       bigint      NOT NULL DEFAULT 0 CHECK (held_micros >= 0),
            hold_reason       text        NULL CHECK (hold_reason IN ('balance', 'subscription')),
            hold_since        timestamptz NULL,
            purchases_cursor  text        NULL,
            config_version    integer     NULL,
            last_sync_at      timestamptz NULL,
            updated_at        timestamptz NOT NULL DEFAULT now(),
            CHECK ((hold_reason IS NULL) = (hold_since IS NULL))
        )"""
    )
    op.execute(
        """CREATE TABLE ln_credit_entries (
            id                      varchar(36) PRIMARY KEY,
            source                  text        NOT NULL UNIQUE
                CHECK (source ~ '^(call|purchase|adjust):[A-Za-z0-9:_-]{1,100}$'),
            amount_micros           bigint      NOT NULL,

            pending                 boolean     NOT NULL DEFAULT false,
            call_id                 text        NULL UNIQUE,
            space_id                varchar(36) NULL,
            user_id                 varchar(36) NULL,
            agent_id                varchar(36) NULL,
            run_id                  varchar(36) NULL,
            operation_kind          text        NULL,
            offering_id             text        NULL,
            provider                text        NULL,
            model                   text        NULL,
            provider_request_id     text        NULL,
            usage                   jsonb       NULL,
            charge_micros           bigint      NULL,
            provider_cost_micros    bigint      NULL,
            pricing_version         integer     NULL,
            reconciliation_state    text        NULL CHECK (reconciliation_state IN ('pending', 'complete', 'needs_review')),
            reconciliation_attempts integer     NOT NULL DEFAULT 0,
            next_reconcile_at       timestamptz NULL,
            actor                   text        NULL,
            reason                  text        NULL,
            created_at              timestamptz NOT NULL DEFAULT now(),
            updated_at              timestamptz NOT NULL DEFAULT now(),
            CHECK ((source LIKE 'call:%') = (call_id IS NOT NULL)),
            CHECK (source NOT LIKE 'purchase:%' OR amount_micros > 0),
            CHECK (source NOT LIKE 'adjust:%' OR (amount_micros <> 0 AND reason IS NOT NULL)),
            CHECK (pending = false OR source LIKE 'call:%')
        )"""
    )
    op.execute(
        """CREATE INDEX ln_credit_entries_reconcile ON ln_credit_entries (reconciliation_state, next_reconcile_at)
            WHERE pending"""
    )
    op.execute("""CREATE INDEX ln_credit_entries_time ON ln_credit_entries (created_at)""")
    op.execute(
        """CREATE FUNCTION ln_credit_entries_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'ln_credit_entries rows are never deleted';
            END IF;
            IF OLD.source NOT LIKE 'call:%' OR OLD.pending = false
               OR NEW.source <> OLD.source OR NEW.call_id IS DISTINCT FROM OLD.call_id THEN
                RAISE EXCEPTION 'ln_credit_entries row % is final', OLD.id;
            END IF;
            RETURN NEW;
        END $$"""
    )
    op.execute(
        """CREATE TRIGGER ln_credit_entries_guard BEFORE UPDATE OR DELETE ON ln_credit_entries
            FOR EACH ROW EXECUTE FUNCTION ln_credit_entries_guard()"""
    )
    op.execute(
        """CREATE TABLE ln_usage_records (
            id                     varchar(36) PRIMARY KEY,
            call_id                text        NOT NULL UNIQUE,
            space_id               varchar(36) NOT NULL,
            user_id                varchar(36) NULL,
            agent_id               varchar(36) NULL,
            run_id                 varchar(36) NULL,
            parent_run_id          varchar(36) NULL,
            thread_id              varchar(36) NULL,
            offering_id            text        NULL,
            provider               text        NOT NULL,
            model                  text        NOT NULL,
            operation_kind         text        NOT NULL DEFAULT 'answer'
                CHECK (operation_kind IN ('answer','setup','retrieval','subagent','compaction','review','voice')),
            billing                text        NOT NULL DEFAULT 'credits'
                CHECK (billing IN ('credits','legacy-v1','dev-unmetered')),
            input_tokens           integer NULL, output_tokens integer NULL,
            cache_read_tokens      integer NULL, cache_write_tokens integer NULL,
            cache_write_1h_tokens  integer NULL, reasoning_tokens integer NULL, total_tokens integer NULL,
            cost_usd               numeric(18,8) NULL,
            provider_cost_usd      numeric(18,8) NULL,
            currency               text        NOT NULL DEFAULT 'usd',
            cost_source            text        NULL,
            pricing_version        integer     NULL,
            pricing_snapshot       jsonb       NULL,
            usage_source           text        NULL,
            provider_request_id    text        NULL,
            created_at             timestamptz NOT NULL DEFAULT now()
        )"""
    )
    op.execute(
        """CREATE INDEX ln_usage_records_space_time ON ln_usage_records (space_id, created_at)
            INCLUDE (agent_id, user_id, cost_usd, operation_kind)"""
    )
    op.execute(
        """CREATE TABLE ln_subscription (
            id                  text        PRIMARY KEY DEFAULT 'customer' CHECK (id = 'customer'),
            status              text        NOT NULL DEFAULT 'unknown'
                CHECK (status IN ('active','expired','cancelled','unknown')),
            current_period_end  timestamptz NULL,
            synced_at           timestamptz NULL,
            wallet              text        NULL,
            recent_payments     jsonb       NOT NULL DEFAULT '[]'::jsonb
        )"""
    )
    op.execute(
        """CREATE TABLE ln_billing_config (
            version      integer     PRIMARY KEY CHECK (version >= 1),
            config       jsonb       NOT NULL,
            received_at  timestamptz NOT NULL DEFAULT now()
        )"""
    )
    backfill(op.get_bind())


def downgrade() -> None:
    op.drop_table("ln_billing_config")
    op.drop_table("ln_subscription")
    op.drop_table("ln_usage_records")
    op.drop_table("ln_credit_entries")
    op.execute("DROP FUNCTION ln_credit_entries_guard()")
    op.drop_table("ln_credit_accounts")
