"""assistant_runs"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_chat"
down_revision = "0006_studies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column("request_sha256", sa.String(length=64), nullable=False),
        sa.Column("request", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("response", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="running", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'running' AND response IS NULL) OR "
            "(status <> 'running' AND response IS NOT NULL)",
            name=op.f("ck_chat_runs_response_state"),
        ),
        sa.CheckConstraint(
            "status IN ('running','completed','failed')", name=op.f("ck_chat_runs_status")
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name=op.f("fk_chat_runs_conversation_id_conversations"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_chat_runs_owner_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_runs")),
        sa.UniqueConstraint("owner_id", "idempotency_key", name=op.f("uq_chat_runs_owner_id")),
    )
    op.create_index(
        op.f("ix_chat_runs_conversation_id"), "chat_runs", ["conversation_id"], unique=False
    )
    op.create_index(op.f("ix_chat_runs_owner_id"), "chat_runs", ["owner_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_chat_runs_owner_id"), table_name="chat_runs")
    op.drop_index(op.f("ix_chat_runs_conversation_id"), table_name="chat_runs")
    op.drop_table("chat_runs")
