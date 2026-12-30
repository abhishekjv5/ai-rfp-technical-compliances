"""Durable parsing attempts. Only complete attempts store evidence."""

from datetime import UTC, datetime

import sqlalchemy as sa

from backend.database.base import Base


class ParsingJob(Base):
    __table__ = sa.Table(
        "parsing_jobs", Base.metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("rfp_id", sa.Uuid, sa.ForeignKey("rfp_documents.id", ondelete="CASCADE")),
        sa.Column("oem_id", sa.Uuid, sa.ForeignKey("oem_documents.id", ondelete="CASCADE")),
        sa.Column("file_hash", sa.String(64), nullable=False),
        sa.Column("revision", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  default=lambda: datetime.now(UTC), server_default=sa.func.now()),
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
    sa.Index(f"uq_parsing_jobs_active_{key}", ParsingJob.__table__.c[key],
             unique=True, postgresql_where=active, sqlite_where=active)
sa.Index("ix_parsing_jobs_queue", ParsingJob.status, ParsingJob.created_at)
