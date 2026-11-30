"""Permite distinguir las alertas originadas en el chat de apoyo."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("alerts_source_type_check", "alerts", schema="core", type_="check")
    op.create_check_constraint("alerts_source_type_check", "alerts",
                               "source_type IN ('questionnaire', 'model', 'manual', 'chat')", schema="core")
    op.execute("UPDATE core.alerts SET source_type = 'chat' "
               "WHERE source_type = 'manual' AND rule_code = 'chat_self_harm'")


def downgrade() -> None:
    op.execute("UPDATE core.alerts SET source_type = 'manual' WHERE source_type = 'chat'")
    op.drop_constraint("alerts_source_type_check", "alerts", schema="core", type_="check")
    op.create_check_constraint("alerts_source_type_check", "alerts",
                               "source_type IN ('questionnaire', 'model', 'manual')", schema="core")
