"""Unpublished PDF maps and operator page reviews."""

from alembic import op
import sqlalchemy as sa

revision = "7dc52803be17"
down_revision = "ea251b932e71"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "pdf_reviews",
        sa.Column("job_id", sa.Uuid, sa.ForeignKey("parsing_jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("pages", sa.JSON, nullable=False),
        sa.Column("decisions", sa.JSON, nullable=False),
        sa.Column("ai", sa.JSON, nullable=False),
    )


def downgrade():
    op.drop_table("pdf_reviews")
