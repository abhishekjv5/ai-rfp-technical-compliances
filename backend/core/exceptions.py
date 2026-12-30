
from typing import Any


class ApplicationError(Exception):
    """Base exception for all application-level errors."""

    error_code = "APPLICATION_ERROR"
    status_code = 500
    default_message = "An unexpected application error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:

        self.message = (
            message
            if message is not None
            else self.default_message
        )

        self.details = (
            dict(details)
            if details is not None
            else {}
        )

        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        """Return a user-facing error representation."""

        return {
            "error_code": self.error_code,
            "message": self.message,
        }


# --------------------------------------------------
# Validation exceptions
# --------------------------------------------------


class ValidationError(ApplicationError):
    """Application input validation failure."""

    error_code = "VALIDATION_ERROR"
    status_code = 400
    default_message = "The supplied input is invalid."


# --------------------------------------------------
# Resource exceptions
# --------------------------------------------------


class ResourceNotFoundError(ApplicationError):
    """Requested application resource does not exist."""

    error_code = "RESOURCE_NOT_FOUND"
    status_code = 404
    default_message = "The requested resource was not found."


class ConflictError(ApplicationError):
    """Operation conflicts with an existing resource."""

    error_code = "RESOURCE_CONFLICT"
    status_code = 409
    default_message = "The operation conflicts with existing data."


class DuplicateResourceError(ConflictError):
    """Resource already exists."""

    error_code = "DUPLICATE_RESOURCE"
    default_message = "The resource already exists."


class InvalidStateError(ConflictError):
    """Operation is not allowed in the current state."""

    error_code = "INVALID_STATE"
    default_message = (
        "The operation is not allowed in the current state."
    )


# --------------------------------------------------
# File validation exceptions
# --------------------------------------------------


class FileValidationError(ValidationError):
    """Uploaded file failed validation."""

    error_code = "FILE_VALIDATION_ERROR"
    default_message = "The uploaded file is invalid."


class UnsupportedFileTypeError(FileValidationError):
    """Uploaded file format is unsupported."""

    error_code = "UNSUPPORTED_FILE_TYPE"
    status_code = 415
    default_message = "The uploaded file format is not supported."


class FileSizeLimitError(FileValidationError):
    """Uploaded file exceeds the permitted size."""

    error_code = "FILE_SIZE_LIMIT_EXCEEDED"
    status_code = 413
    default_message = "The uploaded file exceeds the size limit."


class EmptyFileError(FileValidationError):
    """Uploaded file contains no data."""

    error_code = "EMPTY_FILE"
    default_message = "The uploaded file is empty."


# --------------------------------------------------
# Infrastructure exceptions
# --------------------------------------------------


class FileStorageError(ApplicationError):
    """File storage operation failed."""

    error_code = "FILE_STORAGE_ERROR"
    status_code = 500
    default_message = "The file storage operation failed."


class DatabaseOperationError(ApplicationError):
    """Database operation failed."""

    error_code = "DATABASE_OPERATION_ERROR"
    status_code = 500
    default_message = "The database operation failed."


# --------------------------------------------------
# Document processing exceptions
# --------------------------------------------------


class DocumentProcessingError(ApplicationError):
    """Document extraction or processing failed."""

    error_code = "DOCUMENT_PROCESSING_ERROR"
    status_code = 422
    default_message = "The document could not be processed."


# --------------------------------------------------
# AI exceptions
# --------------------------------------------------


class AIProviderError(ApplicationError):
    """AI provider request failed."""

    error_code = "AI_PROVIDER_ERROR"
    status_code = 503
    default_message = "The AI service is currently unavailable."


class AIResponseError(AIProviderError):
    """AI provider returned an invalid response."""

    error_code = "AI_RESPONSE_ERROR"
    status_code = 502
    default_message = "The AI service returned an invalid response."
