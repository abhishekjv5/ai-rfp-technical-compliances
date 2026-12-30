import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Text,
    Integer,
    DateTime,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database.base import Base


class Requirement(Base):

    __tablename__ = "requirements"

    __table_args__ = (
        UniqueConstraint(
            "rfp_document_id",
            "requirement_number",
            name="uq_requirements_document_number",
        ),
        CheckConstraint(
            "priority IN ('mandatory', 'preferred', 'optional', 'unspecified')",
            name="valid_priority",
        ),
        CheckConstraint(
            "page_number IS NULL OR page_number > 0",
            name="valid_page_number",
        ),
        CheckConstraint(
            "review_status IN ('pending', 'approved', 'rejected')",
            name="valid_review_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    rfp_document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rfp_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    requirement_number: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    requirement_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    original_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    category: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        index=True,
    )

    subcategory: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    priority: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="unspecified",
        server_default="unspecified",
    )

    page_number: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    section_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    source_reference: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    extracted_specifications: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    review_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    review_notes: Mapped[str | None] = mapped_column(
        Text,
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

    rfp_document: Mapped["RFPDocument"] = relationship(
        "RFPDocument",
        back_populates="requirements",
    )

    compliance_results: Mapped[list["ComplianceResult"]] = relationship(
        "ComplianceResult",
        back_populates="requirement",
        passive_deletes="all",
    )