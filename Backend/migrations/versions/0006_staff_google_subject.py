"""Vincula las cuentas del personal con el identificador estable de Google."""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE admin.staff_users ADD COLUMN google_subject text UNIQUE")


def downgrade() -> None:
    op.execute("ALTER TABLE admin.staff_users DROP COLUMN google_subject")
