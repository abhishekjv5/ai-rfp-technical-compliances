from datetime import date, datetime
from enum import Enum
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    TypeAdapter,
    field_validator,
    model_validator,
)


HTTP_URL_ADAPTER = TypeAdapter(HttpUrl)


class OEMDocumentType(str, Enum):
    DATASHEET = "datasheet"
    MANUAL = "manual"
    TECHNICAL_GUIDE = "technical_guide"
    SPECIFICATION_SHEET = "specification_sheet"
    COMPATIBILITY_MATRIX = "compatibility_matrix"
    WHITEPAPER = "whitepaper"
    RELEASE_NOTES = "release_notes"
    CERTIFICATION = "certification"
    OTHER = "other"


class OEMDocumentStatus(str, Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


class OEMDocumentRequestBase(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        frozen=True,
    )

    @field_validator(
        "document_version",
        "source_url",
        mode="before",
        check_fields=False,
    )
    @classmethod
    def normalize_optional_text(cls, value):

        if isinstance(value, str):
            value = value.strip()

            if not value:
                return None

        return value

    @field_validator(
        "document_type",
        mode="before",
        check_fields=False,
    )
    @classmethod
    def normalize_document_type(cls, value):

        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator(
        "source_url",
        check_fields=False,
    )
    @classmethod
    def validate_source_url(cls, value):

        if value is None:
            return None

        parsed_url = HTTP_URL_ADAPTER.validate_python(value)

        if (
            parsed_url.username is not None
            or parsed_url.password is not None
        ):
            raise ValueError(
                "Source URL must not contain credentials."
            )

        return value


class OEMDocumentUpload(OEMDocumentRequestBase):

    product_id: UUID = Field(strict=True)

    file_name: str = Field(
        min_length=1,
        max_length=255,
    )

    content: bytes = Field(
        strict=True,
        min_length=1,
        repr=False,
    )

    document_type: OEMDocumentType = (
        OEMDocumentType.DATASHEET
    )

    document_version: str | None = Field(
        default=None,
        max_length=100,
    )

    publication_date: date | None = None

    source_url: str | None = Field(
        default=None,
        max_length=2048,
    )


class OEMDocumentUpdate(OEMDocumentRequestBase):

    document_type: OEMDocumentType | None = None

    document_version: str | None = Field(
        default=None,
        max_length=100,
    )

    publication_date: date | None = None

    source_url: str | None = Field(
        default=None,
        max_length=2048,
    )

    @model_validator(mode="after")
    def validate_update(self):

        if not self.model_fields_set:
            raise ValueError(
                "At least one document metadata field "
                "must be provided."
            )

        if (
            "document_type" in self.model_fields_set
            and self.document_type is None
        ):
            raise ValueError(
                "Document type cannot be null."
            )

        return self


class OEMDocumentActiveStatus(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
    )

    is_active: bool


class OEMDocumentResponse(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
        frozen=True,
    )

    id: UUID

    product_id: UUID

    file_name: str

    file_type: str

    file_size: int = Field(gt=0)

    file_hash: str = Field(
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-f]{64}$",
    )

    document_type: str

    document_version: str | None

    publication_date: date | None

    source_url: str | None

    is_active: bool

    status: OEMDocumentStatus

    error_message: str | None

    uploaded_at: datetime

    processed_at: datetime | None

    updated_at: datetime

    @property
    def size_mb(self) -> float:

        return round(
            self.file_size / (1024 * 1024),
            2,
        )

    @property
    def is_processed(self) -> bool:

        return self.status == OEMDocumentStatus.PROCESSED


class OEMDocumentListResponse(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    items: list[OEMDocumentResponse]

    total: int = Field(ge=0)

    offset: int = Field(ge=0)

    limit: int = Field(
        ge=1,
        le=1000,
    )

    @property
    def has_more(self) -> bool:

        return self.offset + len(self.items) < self.total


class OEMDocumentSummary(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    total_documents: int = Field(
        default=0,
        ge=0,
    )

    active_documents: int = Field(
        default=0,
        ge=0,
    )

    inactive_documents: int = Field(
        default=0,
        ge=0,
    )

    uploaded_documents: int = Field(
        default=0,
        ge=0,
    )

    processing_documents: int = Field(
        default=0,
        ge=0,
    )

    processed_documents: int = Field(
        default=0,
        ge=0,
    )

    failed_documents: int = Field(
        default=0,
        ge=0,
    )

    total_file_size: int = Field(
        default=0,
        ge=0,
    )

    @property
    def total_size_mb(self) -> float:

        return round(
            self.total_file_size / (1024 * 1024),
            2,
        )

    @property
    def processing_completion_percentage(self) -> float:

        if self.total_documents == 0:
            return 0.0

        return round(
            (
                self.processed_documents
                / self.total_documents
            ) * 100,
            2,
        )


class OEMDocumentDownload(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    document_id: UUID

    file_name: str

    file_type: str

    mime_type: str

    file_size: int = Field(gt=0)

    content: bytes = Field(
        min_length=1,
        repr=False,
    )


class OEMDocumentIntegrity(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    document_id: UUID

    file_exists: bool

    size_matches: bool

    hash_matches: bool

    @property
    def is_valid(self) -> bool:

        return (
            self.file_exists
            and self.size_matches
            and self.hash_matches
        )