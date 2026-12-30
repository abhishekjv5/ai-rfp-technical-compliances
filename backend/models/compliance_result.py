import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Text,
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


class ComplianceResult(Base):

    __tablename__ = "compliance_results"

    __table_args__ = (
        UniqueConstraint(
            "analysis_run_id",
            "requirement_id",
            name="uq_compliance_results_run_requirement",
        ),
        CheckConstraint(
            "ai_status IN ('compliant', 'non_compliant', "
            "'partially_compliant', 'missing_evidence')",
            name="valid_ai_status",
        ),
        CheckConstraint(
            "override_status IS NULL OR "
            "override_status IN ('compliant', 'non_compliant', "
            "'partially_compliant', 'missing_evidence')",
            name="valid_override_status",
        ),
        CheckConstraint(
            "confidence_score IS NULL OR "
            "(confidence_score >= 0 AND confidence_score <= 1)",
            name="valid_confidence_score",
        ),
        CheckConstraint(
            "review_status IN ('pending', 'approved', 'overridden')",
            name="valid_review_status",
        ),
        CheckConstraint(
            "(review_status = 'overridden' "
            "AND override_status IS NOT NULL "
            "AND review_notes IS NOT NULL "
            "AND reviewed_at IS NOT NULL) OR "
            "(review_status != 'overridden' "
            "AND override_status IS NULL)",
            name="valid_override",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("analysis_runs.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("requirements.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    requirement_snapshot: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )

    ai_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
    )

    offered_specification: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    justification: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    deviation: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    confidence_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    comparison_details: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    review_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    override_status: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    review_notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    analysis_run: Mapped["AnalysisRun"] = relationship(
        "AnalysisRun",
        back_populates="compliance_results",
    )

    requirement: Mapped["Requirement"] = relationship(
        "Requirement",
        back_populates="compliance_results",
    )

    evidence: Mapped[list["ComplianceEvidence"]] = relationship(
        "ComplianceEvidence",
        back_populates="compliance_result",
        passive_deletes="all",
        order_by="ComplianceEvidence.evidence_rank",
    )

    @property
    def final_status(self) -> str:
        return self.override_status or self.ai_status