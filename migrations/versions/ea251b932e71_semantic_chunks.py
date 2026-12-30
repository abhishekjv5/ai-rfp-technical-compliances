"""Persist AI-selected chunks and their source locations by parsing attempt."""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB

revision = "ea251b932e71"
down_revision = "6bf87c21a902"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "semantic_chunks",
        sa.Column("job_id", sa.Uuid, sa.ForeignKey("parsing_jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("profile", sa.String(150), primary_key=True),
        sa.Column("position", sa.Integer, primary_key=True),
        sa.Column("planner", sa.String(150), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("sources", JSONB, nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("semantic_chunks")
