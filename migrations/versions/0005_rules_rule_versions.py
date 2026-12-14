"""rule_versions"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_rules"
down_revision = "0004_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rule_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_release_id", sa.Uuid(), nullable=False),
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        sa.Column("rules_revision", sa.String(length=32), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("review_status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("review_note", sa.String(length=1000), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(review_status = 'pending' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
            "(review_status <> 'pending' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name=op.f("ck_rule_versions_review_state"),
        ),
        sa.CheckConstraint(
            "review_status IN ('pending','approved','rejected')",
            name=op.f("ck_rule_versions_review_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_rule_versions_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"], ["users.id"], name=op.f("fk_rule_versions_reviewed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["source_release_id"],
            ["source_releases.id"],
            name=op.f("fk_rule_versions_source_release_id_source_releases"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_versions")),
        sa.UniqueConstraint(
            "source_release_id", "rules_revision", name=op.f("uq_rule_versions_source_release_id")
        ),
    )
    op.create_index(
        op.f("ix_rule_versions_scope_key"), "rule_versions", ["scope_key"], unique=False
    )
    op.create_table(
        "rule_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("rule_version_id", sa.Uuid(), nullable=False),
        sa.Column("previous_rule_version_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("action IN ('activate','rollback')", name=op.f("ck_rule_events_action")),
        sa.CheckConstraint("generation > 0", name=op.f("ck_rule_events_generation")),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_rule_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["previous_rule_version_id"],
            ["rule_versions.id"],
            name=op.f("fk_rule_events_previous_rule_version_id_rule_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["rule_version_id"],
            ["rule_versions.id"],
            name=op.f("fk_rule_events_rule_version_id_rule_versions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_events")),
        sa.UniqueConstraint("scope_key", "generation", name=op.f("uq_rule_events_scope_key")),
    )
    op.create_index(op.f("ix_rule_events_scope_key"), "rule_events", ["scope_key"], unique=False)
    op.create_table(
        "rule_pointers",
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        sa.Column("rule_version_id", sa.Uuid(), nullable=True),
        sa.Column("generation", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("generation >= 0", name=op.f("ck_rule_pointers_generation")),
        sa.ForeignKeyConstraint(
            ["rule_version_id"],
            ["rule_versions.id"],
            name=op.f("fk_rule_pointers_rule_version_id_rule_versions"),
        ),
        sa.PrimaryKeyConstraint("scope_key", name=op.f("pk_rule_pointers")),
    )


def downgrade() -> None:
    op.drop_table("rule_pointers")
    op.drop_index(op.f("ix_rule_events_scope_key"), table_name="rule_events")
    op.drop_table("rule_events")
    op.drop_index(op.f("ix_rule_versions_scope_key"), table_name="rule_versions")
    op.drop_table("rule_versions")
