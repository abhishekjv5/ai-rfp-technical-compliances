
from datetime import datetime
from typing import Literal
from uuid import UUID

from backend.core.file_formats import FileType

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
)


RFPDocumentStatus = Literal[
    "uploaded",
    "processing",
    "processed",
    "failed",
]


RFPFileType = FileType


# ==================================================
# RFP document upload request
# ==================================================


class RFPDocumentUpload(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
    )

    project_id: UUID

    file_name: str = Field(
        min_length=1,
        max_length=255,
    )

    content: bytes = Field(
        repr=False,
    )


# ==================================================
# RFP document response
# ==================================================


class RFPDocumentResponse(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
        frozen=True,
    )

    id: UUID

    project_id: UUID

    file_name: str

    file_type: RFPFileType

    file_size: int = Field(
        gt=0,
    )

    file_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$",
    )

    status: RFPDocumentStatus

    error_message: str | None

    uploaded_at: datetime

    processed_at: datetime | None

    @property
    def size_mb(self) -> float:

        return self.file_size / (1024 * 1024)


# ==================================================
# Paginated RFP document response
# ==================================================


class RFPDocumentListResponse(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    items: list[RFPDocumentResponse]

    total: int = Field(
        ge=0,
    )

    offset: int = Field(
        ge=0,
    )

    limit: int = Field(
        ge=1,
        le=1000,
    )

    @property
    def has_more(self) -> bool:

        return (
            self.offset + len(self.items)
            < self.total
        )


# ==================================================
# RFP document processing summary
# ==================================================


class RFPDocumentSummary(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    uploaded: int = Field(
        default=0,
        ge=0,
    )

    processing: int = Field(
        default=0,
        ge=0,
    )

    processed: int = Field(
        default=0,
        ge=0,
    )

    failed: int = Field(
        default=0,
        ge=0,
    )

    @property
    def total(self) -> int:

        return (
            self.uploaded
            + self.processing
            + self.processed
            + self.failed
        )

    @property
    def processing_progress(self) -> float:

        if self.total == 0:

            return 0.0

        return (
            self.processed / self.total
        ) * 100


# ==================================================
# RFP document download response
# ==================================================


class RFPDocumentDownload(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    document_id: UUID

    file_name: str

    file_type: RFPFileType

    mime_type: str

    file_size: int = Field(
        gt=0,
    )

    content: bytes = Field(
        repr=False,
    )


# ==================================================
# RFP document integrity response
# ==================================================


class RFPDocumentIntegrityResponse(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    document_id: UUID

    file_exists: bool

    is_valid: bool

    expected_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$",
    )

    message: str
