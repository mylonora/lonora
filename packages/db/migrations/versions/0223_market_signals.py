"""Invalidate market and workspace snapshots on commit."""

from alembic import op

revision = "0223_market_signals"
down_revision = "0222_ticket_pins"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE FUNCTION ln_market_change() RETURNS trigger AS $$
        DECLARE change_kind text;
        BEGIN
            change_kind := CASE
                WHEN NEW.kind = 'market.quote_updated' OR NEW.kind LIKE 'market_data.%'
                    THEN 'market_quotes'
                WHEN NEW.kind = 'cloud_charts.scene_updated' THEN 'chart_scene'
                WHEN NEW.kind IN (
                    'cloud_charts.created', 'cloud_charts.updated', 'cloud_charts.deleted'
                ) THEN 'charts'
                WHEN NEW.kind = 'opportunity.transition' THEN 'market_opportunities'
                WHEN NEW.kind LIKE 'broker_sessions.%'
                    OR NEW.kind IN ('broker_identity.updated', 'broker.degraded', 'broker.recovered')
                    THEN 'market_connections'
                WHEN NEW.kind LIKE 'trading.operation_%' OR NEW.kind = 'trading.receipt_posted'
                    OR NEW.kind = 'broker.external_activity'
                    THEN 'market_account'
            END;
            IF change_kind IS NOT NULL THEN
                PERFORM pg_notify('lonora_changes', json_build_object(
                    'topic', 'user:' || NEW.owner_id, 'change', change_kind)::text);
            END IF;
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER ln_market_change AFTER INSERT ON ln_events
        FOR EACH ROW EXECUTE FUNCTION ln_market_change()""")

    op.execute("""CREATE FUNCTION ln_workspace_change() RETURNS trigger AS $$
        BEGIN
            IF TG_TABLE_NAME = 'ln_workspace_running' AND TG_OP = 'UPDATE' THEN
                IF NEW.processes::jsonb = OLD.processes::jsonb
                    AND NEW.listed_at - OLD.listed_at < interval '60 seconds' THEN
                    RETURN NULL;
                END IF;
            END IF;
            PERFORM pg_notify('lonora_changes', json_build_object(
                'topic', 'user:' || NEW.owner_id, 'change', 'workspace_running')::text);
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER ln_workspace_change AFTER INSERT OR UPDATE ON ln_workspace_running
        FOR EACH ROW EXECUTE FUNCTION ln_workspace_change()""")
    op.execute("""CREATE TRIGGER ln_workspace_stop_change AFTER INSERT OR UPDATE OF done_at
        ON ln_workspace_stops FOR EACH ROW EXECUTE FUNCTION ln_workspace_change()""")


def downgrade() -> None:
    op.execute("DROP TRIGGER ln_workspace_stop_change ON ln_workspace_stops")
    op.execute("DROP TRIGGER ln_workspace_change ON ln_workspace_running")
    op.execute("DROP FUNCTION ln_workspace_change()")
    op.execute("DROP TRIGGER ln_market_change ON ln_events")
    op.execute("DROP FUNCTION ln_market_change()")
