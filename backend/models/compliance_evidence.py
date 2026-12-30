import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Text,
    Integer,
    Float,
    DateTime,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database.base import Base


class ComplianceEvidence(Base):

    __tablename__ = "compliance_evidence"

    __table_args__ = (
        UniqueConstraint(
            "compliance_result_id",
            "evidence_rank",
            name="uq_compliance_evidence_result_rank",
        ),
        CheckConstraint(
            "evidence_type IN "
            "('supporting', 'contradicting', 'contextual')",
            name="valid_evidence_type",
        ),
        CheckConstraint(
            "evidence_rank > 0",
            name="valid_evidence_rank",
        ),
        CheckConstraint(
            "similarity_score IS NULL OR "
            "(similarity_score >= -1 AND similarity_score <= 1)",
            name="valid_similarity_score",
        ),
        CheckConstraint(
            "page_number IS NULL OR page_number > 0",
            name="valid_page_number",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    compliance_result_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("compliance_results.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    document_chunk_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("document_chunks.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    evidence_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    evidence_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    evidence_rank: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    similarity_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    page_number: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    section_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    source_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    explanation: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    compliance_result: Mapped["ComplianceResult"] = relationship(
        "ComplianceResult",
        back_populates="evidence",
    )

    document_chunk: Mapped["DocumentChunk"] = relationship(
        "DocumentChunk",
        back_populates="compliance_evidence",
    )