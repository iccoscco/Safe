"""Contadores temporales para limitar intentos de autenticación."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE admin.auth_attempts (
            key text PRIMARY KEY,
            attempts integer NOT NULL CHECK (attempts > 0),
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("CREATE INDEX auth_attempts_expires_idx ON admin.auth_attempts (expires_at)")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON admin.auth_attempts TO gsti_api")


def downgrade() -> None:
    op.execute("DROP TABLE admin.auth_attempts")
