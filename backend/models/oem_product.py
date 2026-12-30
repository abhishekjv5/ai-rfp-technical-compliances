
import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Text,
    Boolean,
    DateTime,
    Index,
    func,
    true,
)

from sqlalchemy.dialects.postgresql import UUID

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
    relationship,
)

from backend.database.base import Base


class OEMProduct(Base):

    __tablename__ = "oem_products"

    # ==================================================
    # Primary key
    # ==================================================

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # ==================================================
    # Product identity
    # ==================================================

    manufacturer: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )

    model_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # ==================================================
    # Product classification
    # ==================================================

    product_family: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    category: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    # ==================================================
    # Additional product information
    # ==================================================

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    official_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ==================================================
    # Product lifecycle
    # ==================================================

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=true(),
    )

    # ==================================================
    # Audit timestamps
    # ==================================================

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

    # ==================================================
    # Database indexes
    # ==================================================

    __table_args__ = (
        Index(
            "uq_oem_products_manufacturer_model_ci",
            func.lower(manufacturer),
            func.lower(model_name),
            unique=True,
        ),
    )

    # ==================================================
    # Relationships
    # ==================================================

    oem_documents: Mapped[list["OEMDocument"]] = relationship(
        "OEMDocument",
        back_populates="product",
        passive_deletes="all",
    )

    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(
        "AnalysisRun",
        back_populates="product",
        passive_deletes="all",
    )
