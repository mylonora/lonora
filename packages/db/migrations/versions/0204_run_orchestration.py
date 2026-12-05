"""Expand runs, steering and events while the v1 gateway keeps its existing columns."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.engine import Connection

revision = "0204_run_orchestration"
down_revision = "0203_users_spaces"
branch_labels = None
depends_on = None

RUN_COLUMNS = (
    "wake_at",
    "client_nonce",
    "source_message_id",
    "retry_of_run_id",
    "routine_id",
    "runtime_checkpoint",
    "pending_tool_call_id",
    "error_message",
    "started_at",
    "finished_at",
    "first_response_at",
    "retryable",
    "outcome_returned_at",
    "model_pin",
    "offering_id",
    "model_provider",
    "model_id",
    "thinking_level",
    "model_config_version",
)
STEERING_COLUMNS = (
    "claimed_at",
    "claimed_attempt",
    "agent_id",
    "user_id",
    "origin_trigger",
    "model_pin",
)
THREAD_COLUMNS = (
    "next_event_seq",
    "history_compaction_summary",
    "history_compaction_through_seq",
    "history_compaction_version",
    "history_compaction_retry_after_seq",
)


def backfill(connection: Connection) -> None:
    """Copy v1 scheduling and assign event sequences without resetting any assigned cursor."""
    connection.execute(
        sa.text(
            """UPDATE ln_runs SET wake_at =
                  CAST(execution_state->'environment'->'retry'->>'not_before' AS timestamptz)
            WHERE wake_at IS NULL AND pg_input_is_valid(
                  execution_state->'environment'->'retry'->>'not_before', 'timestamp with time zone')"""
        )
    )
    connection.execute(
        sa.text(
            """UPDATE ln_runs r SET source_message_id = m.id FROM ln_messages m
            WHERE r.source_message_id IS NULL AND m.thread_id = r.thread_id AND m.seq = r.input_seq"""
        )
    )
    connection.execute(
        sa.text(
            """WITH candidates AS (
                SELECT DISTINCT ON (s.message_id, r.agent_id) s.id, r.agent_id, r.trigger
                FROM ln_steering s JOIN ln_runs r ON r.id = s.run_id
                WHERE s.agent_id IS NULL AND NOT EXISTS (
                    SELECT 1 FROM ln_steering present
                    WHERE present.message_id = s.message_id AND present.agent_id = r.agent_id
                )
                ORDER BY s.message_id, r.agent_id, s.consumed DESC, r.created_at, s.id
            )
            UPDATE ln_steering s SET agent_id = c.agent_id, origin_trigger = c.trigger
            FROM candidates c WHERE s.id = c.id"""
        )
    )
    # Tenancy may finish after steering has already been associated with an agent.
    connection.execute(
        sa.text(
            """UPDATE ln_steering s SET user_id = r.user_id FROM ln_runs r
            WHERE s.run_id = r.id AND s.agent_id = r.agent_id
                AND s.user_id IS NULL AND r.user_id IS NOT NULL"""
        )
    )
    connection.execute(
        sa.text(
            """WITH missing AS (
                SELECT cursor, t.next_event_seq - 1 + row_number()
                    OVER (PARTITION BY e.thread_id ORDER BY cursor) AS seq
                FROM ln_events e JOIN ln_threads t ON t.id = e.thread_id
                WHERE e.seq IS NULL
            )
            UPDATE ln_events e SET seq = m.seq FROM missing m WHERE e.cursor = m.cursor"""
        )
    )
    connection.execute(
        sa.text(
            """UPDATE ln_threads t SET next_event_seq = greatest(t.next_event_seq, events.last + 1)
            FROM (SELECT thread_id, max(seq) AS last FROM ln_events GROUP BY thread_id) events
            WHERE t.id = events.thread_id AND t.next_event_seq <= events.last"""
        )
    )


def upgrade() -> None:
    for column in (
        sa.Column("wake_at", sa.DateTime(timezone=True)),
        sa.Column("client_nonce", sa.Text()),
        sa.Column(
            "source_message_id", sa.String(36), sa.ForeignKey("ln_messages.id", ondelete="SET NULL")
        ),
        sa.Column(
            "retry_of_run_id", sa.String(36), sa.ForeignKey("ln_runs.id", ondelete="SET NULL")
        ),
        sa.Column(
            "routine_id", sa.String(36), sa.ForeignKey("ln_routines.id", ondelete="SET NULL")
        ),
        sa.Column("runtime_checkpoint", postgresql.JSONB()),
        sa.Column("pending_tool_call_id", sa.Text()),
        sa.Column("error_message", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("first_response_at", sa.DateTime(timezone=True)),
        sa.Column("retryable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("outcome_returned_at", sa.DateTime(timezone=True)),
        sa.Column("model_pin", postgresql.JSONB()),
        sa.Column("offering_id", sa.Text()),
        sa.Column("model_provider", sa.Text()),
        sa.Column("model_id", sa.Text()),
        sa.Column("thinking_level", sa.Text()),
        sa.Column("model_config_version", sa.Integer()),
    ):
        op.add_column("ln_runs", column)
    op.create_unique_constraint(
        "ln_runs_thread_client_nonce", "ln_runs", ["thread_id", "client_nonce"]
    )
    op.create_unique_constraint("ln_runs_retry_origin", "ln_runs", ["retry_of_run_id"])
    op.create_index("ln_runs_wake", "ln_runs", ["status", "wake_at"])
    op.create_index("ln_runs_lane", "ln_runs", ["thread_id", "agent_id", "status"])

    for column in (
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("claimed_attempt", sa.Integer()),
        sa.Column("agent_id", sa.String(36), sa.ForeignKey("ln_agents.id")),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("ln_users.id")),
        sa.Column("origin_trigger", sa.String(32)),
        sa.Column("model_pin", postgresql.JSONB()),
    ):
        op.add_column("ln_steering", column)
    op.alter_column("ln_steering", "run_id", existing_type=sa.String(36), nullable=True)
    # The v1 uniqueness rule stays in force for v1 rows, which do not write agent_id.
    op.create_unique_constraint(
        "ln_steering_agent_message", "ln_steering", ["message_id", "agent_id"]
    )

    for column in (
        sa.Column("next_event_seq", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("history_compaction_summary", sa.Text()),
        sa.Column("history_compaction_through_seq", sa.BigInteger()),
        sa.Column("history_compaction_version", sa.Integer()),
        sa.Column("history_compaction_retry_after_seq", sa.BigInteger()),
    ):
        op.add_column("ln_threads", column)
    op.add_column("ln_events", sa.Column("seq", sa.BigInteger()))
    op.add_column(
        "ln_events", sa.Column("transient", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.create_unique_constraint("ln_events_thread_seq", "ln_events", ["thread_id", "seq"])
    op.create_index(
        "ln_events_transient_run", "ln_events", ["run_id"], postgresql_where=sa.text("transient")
    )

    op.create_table(
        "ln_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "run_id", sa.String(36), sa.ForeignKey("ln_runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("lease_owner", sa.String(120), nullable=False),
        sa.Column("fence", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.String(12)),
        sa.Column("error", sa.Text()),
        sa.CheckConstraint(
            "outcome IN ('completed','failed','lost','paused')", name="ln_attempts_outcome"
        ),
        sa.UniqueConstraint("run_id", "number", name="ln_attempts_run_number"),
    )
    op.create_table(
        "ln_workers",
        sa.Column("id", sa.String(120), primary_key=True),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "liveness", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
    )

    op.execute(
        """CREATE FUNCTION ln_run_lease_signal() RETURNS trigger AS $$
        BEGIN
            PERFORM pg_notify('run_lease:' || NEW.id, NEW.status);
            RETURN NEW;
        END $$ LANGUAGE plpgsql"""
    )
    op.execute(
        """CREATE TRIGGER ln_runs_lease_signal AFTER UPDATE ON ln_runs FOR EACH ROW
        WHEN (OLD.status IS DISTINCT FROM NEW.status
              OR OLD.lease_owner IS DISTINCT FROM NEW.lease_owner
              OR OLD.lease_fence IS DISTINCT FROM NEW.lease_fence)
        EXECUTE FUNCTION ln_run_lease_signal()"""
    )
    backfill(op.get_bind())


def downgrade() -> None:
    op.execute("DROP TRIGGER ln_runs_lease_signal ON ln_runs")
    op.execute("DROP FUNCTION ln_run_lease_signal()")
    op.drop_table("ln_workers")
    op.drop_table("ln_attempts")
    op.drop_index("ln_events_transient_run", table_name="ln_events")
    for name in ("transient", "seq"):
        op.drop_column("ln_events", name)
    for name in THREAD_COLUMNS:
        op.drop_column("ln_threads", name)
    op.alter_column("ln_steering", "run_id", existing_type=sa.String(36), nullable=False)
    for name in STEERING_COLUMNS:
        op.drop_column("ln_steering", name)
    op.drop_index("ln_runs_lane", table_name="ln_runs")
    for name in RUN_COLUMNS:
        op.drop_column("ln_runs", name)
