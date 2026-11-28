"""Prioriza los pasos del reloj en los bloques compartidos con Health Connect."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def _replace_daily_sensor(source: str, exclude_overlap: str = "") -> None:
    op.execute(f"""
        CREATE OR REPLACE VIEW analytics.v_daily_sensor AS
        SELECT p.code AS participant_code,
               o.metric,
               {source} AS source,
               CASE WHEN m.granularity = 'night'
                    THEN (o.window_end AT TIME ZONE 'America/Lima')::date
                    ELSE (o.window_start AT TIME ZONE 'America/Lima')::date
               END AS day,
               CASE m.daily_agg
                    WHEN 'sum' THEN sum(o.value)
                    WHEN 'mean' THEN avg(o.value)
                    ELSE max(o.value)
               END AS value,
               count(*) AS n_windows
        FROM core.sensor_observations o
        JOIN core.participants p ON p.id = o.participant_id
        JOIN core.metric_definitions m ON m.code = o.metric
        WHERE p.status <> 'withdrawn'
        {exclude_overlap}
        GROUP BY 1, 2, 3, 4, m.granularity, m.daily_agg
    """)


def upgrade() -> None:
    # Las filas originales del reloj quedan disponibles en el tablero.
    # Para el modelo, los pasos del reloj y los bloques restantes forman una sola serie diaria.
    _replace_daily_sensor(
        "CASE WHEN o.metric = 'steps' AND o.source IN ('fitpro', 'gadgetbridge') "
        "THEN 'health_connect' ELSE o.source END",
        """
        AND NOT (
            o.metric = 'steps' AND o.source IN ('health_connect', 'fitpro') AND EXISTS (
                SELECT 1 FROM core.sensor_observations watch
                WHERE watch.participant_id = o.participant_id
                  AND watch.metric = o.metric
                  AND watch.source IN ('fitpro', 'gadgetbridge')
                  AND (o.source = 'health_connect' OR watch.source = 'gadgetbridge')
                  AND watch.window_start = o.window_start
            )
        )
        """,
    )


def downgrade() -> None:
    _replace_daily_sensor("o.source")
