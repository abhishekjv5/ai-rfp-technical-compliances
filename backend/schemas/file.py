
from typing import Literal
from uuid import UUID

from backend.core.file_formats import FileType

from pydantic import BaseModel, ConfigDict, Field


class ValidatedFile(BaseModel):
    """Metadata returned after successful file validation."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    file_name: str = Field(
        min_length=1,
        max_length=255,
    )

    file_type: FileType

    file_size: int = Field(gt=0)

    file_hash: str = Field(
        pattern=r"^[a-f0-9]{64}$"
    )

    mime_type: str

    @property
    def size_mb(self) -> float:

        return self.file_size / (1024 * 1024)


class StoredFile(ValidatedFile):
    """Metadata returned after successful file storage."""

    document_id: UUID

    owner_id: UUID

    document_category: Literal["rfp", "oem"]

    file_path: str = Field(min_length=1)
