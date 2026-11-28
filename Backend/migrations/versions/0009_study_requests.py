"""Solicitudes de participación creadas desde una cuenta personal."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE identity.study_requests (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            account_id uuid NOT NULL UNIQUE REFERENCES identity.app_accounts(id) ON DELETE CASCADE,
            participant_id uuid UNIQUE REFERENCES core.participants(id) ON DELETE CASCADE,
            contact_email_enc bytea,
            status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'declined')),
            requested_at timestamptz NOT NULL DEFAULT now(),
            CHECK ((status = 'approved') = (participant_id IS NOT NULL)),
            CHECK ((status = 'pending') = (contact_email_enc IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE INDEX study_requests_pending_idx
        ON identity.study_requests (requested_at, id) WHERE status = 'pending'
    """)
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON identity.study_requests TO gsti_api")


def downgrade() -> None:
    op.execute("DROP TABLE identity.study_requests")
