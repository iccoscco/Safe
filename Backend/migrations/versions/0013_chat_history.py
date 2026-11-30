"""Historial cifrado del chat por cuenta de la app."""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE core.devices ADD COLUMN chat_account_id uuid
        REFERENCES identity.app_accounts(id) ON DELETE SET NULL
    """)
    # Sin un acceso directo configurado, una instalación autenticada para una
    # solicitud aprobada solo pudo iniciarse con la cuenta personal solicitante.
    op.execute("""
        UPDATE core.devices AS d SET chat_account_id = r.account_id
        FROM identity.study_requests AS r
        WHERE r.participant_id = d.participant_id AND r.status = 'approved'
          AND d.installation_id IS NOT NULL AND d.revoked_at IS NULL
          AND NOT EXISTS (SELECT 1 FROM identity.participant_accounts AS a
                          WHERE a.participant_id = d.participant_id)
    """)
    op.execute("""
        CREATE TABLE identity.chat_conversations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            account_id uuid UNIQUE REFERENCES identity.app_accounts(id) ON DELETE CASCADE,
            participant_id uuid UNIQUE REFERENCES core.participants(id) ON DELETE CASCADE,
            generation uuid NOT NULL DEFAULT gen_random_uuid(),
            CHECK ((account_id IS NULL) <> (participant_id IS NULL))
        )
    """)
    op.execute("""
        CREATE TABLE identity.chat_turns (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            conversation_id uuid NOT NULL REFERENCES identity.chat_conversations(id) ON DELETE CASCADE,
            client_id uuid NOT NULL,
            payload_enc bytea NOT NULL,
            UNIQUE (conversation_id, client_id)
        )
    """)
    op.execute("CREATE INDEX chat_turns_conversation_order_idx ON identity.chat_turns (conversation_id, id DESC)")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON identity.chat_conversations, identity.chat_turns TO gsti_api")
    op.execute("GRANT USAGE ON SEQUENCE identity.chat_turns_id_seq TO gsti_api")


def downgrade() -> None:
    op.execute("DROP TABLE identity.chat_turns")
    op.execute("DROP TABLE identity.chat_conversations")
    op.execute("ALTER TABLE core.devices DROP COLUMN chat_account_id")
