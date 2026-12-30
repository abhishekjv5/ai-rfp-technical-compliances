"""Persist document parsing attempts."""

from alembic import op
import sqlalchemy as sa

revision = "6bf87c21a902"
down_revision = "d1755d1a75f7"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "parsing_jobs",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("rfp_id", sa.Uuid, sa.ForeignKey("rfp_documents.id", ondelete="CASCADE")),
        sa.Column("oem_id", sa.Uuid, sa.ForeignKey("oem_documents.id", ondelete="CASCADE")),
        sa.Column("file_hash", sa.String(64), nullable=False),
        sa.Column("revision", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("error_code", sa.String(64)),
        sa.Column("result", sa.Text),
        sa.CheckConstraint("(rfp_id IS NULL) <> (oem_id IS NULL)", name="one_source"),
        sa.CheckConstraint("status IN ('queued','running','complete','partial','failed','cancelled')",
                           name="valid_status"),
        sa.CheckConstraint("(status = 'complete') = (result IS NOT NULL)", name="complete_result"),
    )
    active = sa.text("status IN ('queued','running')")
    for key in ("rfp_id", "oem_id"):
        op.create_index(f"uq_parsing_jobs_active_{key}", "parsing_jobs", [key],
                        unique=True, postgresql_where=active, sqlite_where=active)
    op.create_index("ix_parsing_jobs_queue", "parsing_jobs", ["status", "created_at"])


def downgrade():
    op.drop_table("parsing_jobs")
