"""Job-scoped vectors shared by RFP and OEM documents."""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB

from backend.database.base import Base


class SemanticChunk(Base):
    __table__ = sa.Table(
        "semantic_chunks", Base.metadata,
        sa.Column("job_id", sa.Uuid, sa.ForeignKey("parsing_jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("profile", sa.String(150), primary_key=True),
        sa.Column("position", sa.Integer, primary_key=True),
        sa.Column("planner", sa.String(150), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("sources", JSONB, nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
