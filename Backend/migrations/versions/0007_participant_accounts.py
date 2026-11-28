"""Cuentas de participantes para el inicio de sesión en Android."""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE identity.participant_accounts (
            participant_id uuid PRIMARY KEY REFERENCES core.participants(id) ON DELETE CASCADE,
            email_hmac text NOT NULL UNIQUE,
            password_hash text,
            google_subject_hmac text UNIQUE
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON identity.participant_accounts TO gsti_api")
    op.execute("ALTER TABLE core.devices ADD COLUMN installation_id uuid")
    op.execute("ALTER TABLE core.devices ADD UNIQUE (participant_id, installation_id)")


def downgrade() -> None:
    op.execute("ALTER TABLE core.devices DROP COLUMN installation_id")
    op.execute("DROP TABLE identity.participant_accounts")
