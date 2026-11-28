"""Cuentas y sesiones del uso personal de Android."""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE identity.app_accounts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            password_email_hmac text UNIQUE,
            password_hash text,
            google_subject_hmac text UNIQUE,
            CHECK ((password_email_hmac IS NULL) = (password_hash IS NULL)),
            CHECK (password_hash IS NOT NULL OR google_subject_hmac IS NOT NULL)
        )
    """)
    op.execute("""
        CREATE TABLE identity.app_sessions (
            account_id uuid REFERENCES identity.app_accounts(id) ON DELETE CASCADE,
            installation_id uuid,
            token_hash text NOT NULL UNIQUE,
            expires_at timestamptz NOT NULL,
            PRIMARY KEY (account_id, installation_id)
        )
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON identity.app_accounts, identity.app_sessions TO gsti_api")


def downgrade() -> None:
    op.execute("DROP TABLE identity.app_sessions")
    op.execute("DROP TABLE identity.app_accounts")
