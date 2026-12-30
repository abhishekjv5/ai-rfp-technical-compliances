import sqlalchemy as sa

from backend.database.base import Base


class PdfReview(Base):
    __table__ = sa.Table(
        "pdf_reviews", Base.metadata,
        sa.Column("job_id", sa.Uuid, sa.ForeignKey("parsing_jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("pages", sa.JSON, nullable=False),
        sa.Column("decisions", sa.JSON, nullable=False),
        sa.Column("ai", sa.JSON, nullable=False),
    )
