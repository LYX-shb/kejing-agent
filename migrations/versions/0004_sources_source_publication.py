"""source_publication"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_sources"
down_revision = "0003_imports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "source_releases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("import_job_id", sa.Uuid(), nullable=False),
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        sa.Column("version_label", sa.String(length=120), nullable=False),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("scope", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("parser_revision", sa.String(length=24), nullable=False),
        sa.Column("units", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("character_count", sa.Integer(), nullable=False),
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
            name=op.f("ck_source_releases_review_state"),
        ),
        sa.CheckConstraint(
            "review_status IN ('pending','approved','rejected')",
            name=op.f("ck_source_releases_review_status"),
        ),
        sa.CheckConstraint("character_count > 0", name=op.f("ck_source_releases_character_count")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_source_releases_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["import_job_id"],
            ["import_jobs.id"],
            name=op.f("fk_source_releases_import_job_id_import_jobs"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"], ["users.id"], name=op.f("fk_source_releases_reviewed_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_releases")),
        sa.UniqueConstraint("import_job_id", name=op.f("uq_source_releases_import_job_id")),
        sa.UniqueConstraint(
            "scope_key", "version_label", name=op.f("uq_source_releases_scope_key")
        ),
    )
    op.create_index(
        op.f("ix_source_releases_scope_key"), "source_releases", ["scope_key"], unique=False
    )
    op.create_table(
        "publication_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("release_id", sa.Uuid(), nullable=False),
        sa.Column("previous_release_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('publish','rollback')", name=op.f("ck_publication_events_action")
        ),
        sa.CheckConstraint("generation > 0", name=op.f("ck_publication_events_generation")),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["users.id"], name=op.f("fk_publication_events_actor_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["previous_release_id"],
            ["source_releases.id"],
            name=op.f("fk_publication_events_previous_release_id_source_releases"),
        ),
        sa.ForeignKeyConstraint(
            ["release_id"],
            ["source_releases.id"],
            name=op.f("fk_publication_events_release_id_source_releases"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_publication_events")),
        sa.UniqueConstraint(
            "scope_key", "generation", name=op.f("uq_publication_events_scope_key")
        ),
    )
    op.create_index(
        op.f("ix_publication_events_release_id"), "publication_events", ["release_id"], unique=False
    )
    op.create_index(
        op.f("ix_publication_events_scope_key"), "publication_events", ["scope_key"], unique=False
    )
    op.create_table(
        "publication_pointers",
        sa.Column("scope_key", sa.String(length=64), nullable=False),
        sa.Column("release_id", sa.Uuid(), nullable=True),
        sa.Column("generation", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint("generation >= 0", name=op.f("ck_publication_pointers_generation")),
        sa.ForeignKeyConstraint(
            ["release_id"],
            ["source_releases.id"],
            name=op.f("fk_publication_pointers_release_id_source_releases"),
        ),
        sa.PrimaryKeyConstraint("scope_key", name=op.f("pk_publication_pointers")),
    )


def downgrade() -> None:
    op.drop_table("publication_pointers")
    op.drop_index(op.f("ix_publication_events_scope_key"), table_name="publication_events")
    op.drop_index(op.f("ix_publication_events_release_id"), table_name="publication_events")
    op.drop_table("publication_events")
    op.drop_index(op.f("ix_source_releases_scope_key"), table_name="source_releases")
    op.drop_table("source_releases")
