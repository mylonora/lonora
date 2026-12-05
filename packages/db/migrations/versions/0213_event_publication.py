"""Expand event delivery with a public cursor and a committed readiness signal."""

import sqlalchemy as sa
from alembic import op

revision = "0213_event_publication"
down_revision = "0212_push"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ln_events", sa.Column("public_cursor", sa.BigInteger()))
    op.execute("""UPDATE ln_events SET public_cursor = CAST(payload->>'_ln_public_cursor' AS bigint)
                  WHERE payload->>'_ln_public_cursor' IS NOT NULL""")
    op.create_index("ln_events_space_public", "ln_events", ["space_id", "public_cursor"])
    op.create_index(
        "ln_events_public_unassigned",
        "ln_events",
        ["cursor"],
        postgresql_where=sa.text("public_cursor IS NULL"),
    )
    op.execute("""CREATE FUNCTION ln_event_ready() RETURNS trigger AS $$
        BEGIN
            IF NEW.space_id IS NOT NULL THEN
                PERFORM pg_notify('lonora_events', json_build_object(
                     'topic', 'space:' || NEW.space_id, 'cursor', NEW.cursor)::text);
            END IF;
            RETURN NEW;
        END $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER ln_events_ready AFTER INSERT ON ln_events FOR EACH ROW
                  EXECUTE FUNCTION ln_event_ready()""")


def downgrade() -> None:
    op.execute("DROP TRIGGER ln_events_ready ON ln_events")
    op.execute("DROP FUNCTION ln_event_ready()")
    op.drop_index("ln_events_space_public", table_name="ln_events")
    op.drop_index("ln_events_public_unassigned", table_name="ln_events")
    op.drop_column("ln_events", "public_cursor")
