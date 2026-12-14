"""personal_study_snapshots"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_studies"
down_revision = "0005_rules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "study_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("rule_version_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column("request_sha256", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_study_snapshots_owner_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["rule_version_id"],
            ["rule_versions.id"],
            name=op.f("fk_study_snapshots_rule_version_id_rule_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_study_snapshots")),
        sa.UniqueConstraint(
            "owner_id", "idempotency_key", name=op.f("uq_study_snapshots_owner_id")
        ),
    )
    op.create_index(
        op.f("ix_study_snapshots_owner_id"), "study_snapshots", ["owner_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_study_snapshots_owner_id"), table_name="study_snapshots")
    op.drop_table("study_snapshots")
