
import pytest

from backend.core.exceptions import (
    ApplicationError,
    ValidationError,
    ResourceNotFoundError,
    ConflictError,
    DuplicateResourceError,
    InvalidStateError,
    FileValidationError,
    UnsupportedFileTypeError,
    FileSizeLimitError,
    EmptyFileError,
    FileStorageError,
    DatabaseOperationError,
    DocumentProcessingError,
    AIProviderError,
    AIResponseError,
)


pytestmark = pytest.mark.unit


def test_default_error_message():

    error = ApplicationError()

    assert str(error) == error.default_message


def test_custom_error_message():

    error = ResourceNotFoundError(
        "Customer project not found."
    )

    assert str(error) == "Customer project not found."


def test_error_details():

    error = ValidationError(
        details={"field": "project_name"}
    )

    assert error.details == {
        "field": "project_name"
    }


def test_default_details_are_independent():

    first = ApplicationError()
    second = ApplicationError()

    first.details["field"] = "name"

    assert second.details == {}


def test_error_serialization():

    error = ResourceNotFoundError(
        "Project not found."
    )

    assert error.to_dict() == {
        "error_code": "RESOURCE_NOT_FOUND",
        "message": "Project not found.",
    }


def test_internal_details_not_exposed():

    error = DatabaseOperationError(
        details={
            "internal_reference": "diagnostic-only"
        }
    )

    assert "details" not in error.to_dict()


@pytest.mark.parametrize(
    "exception_class, expected_code, expected_status",
    [
        (ApplicationError, "APPLICATION_ERROR", 500),
        (ValidationError, "VALIDATION_ERROR", 400),
        (ResourceNotFoundError, "RESOURCE_NOT_FOUND", 404),
        (ConflictError, "RESOURCE_CONFLICT", 409),
        (DuplicateResourceError, "DUPLICATE_RESOURCE", 409),
        (InvalidStateError, "INVALID_STATE", 409),
        (FileValidationError, "FILE_VALIDATION_ERROR", 400),
        (UnsupportedFileTypeError, "UNSUPPORTED_FILE_TYPE", 415),
        (FileSizeLimitError, "FILE_SIZE_LIMIT_EXCEEDED", 413),
        (EmptyFileError, "EMPTY_FILE", 400),
        (FileStorageError, "FILE_STORAGE_ERROR", 500),
        (DatabaseOperationError, "DATABASE_OPERATION_ERROR", 500),
        (DocumentProcessingError, "DOCUMENT_PROCESSING_ERROR", 422),
        (AIProviderError, "AI_PROVIDER_ERROR", 503),
        (AIResponseError, "AI_RESPONSE_ERROR", 502),
    ],
)
def test_exception_metadata(
    exception_class,
    expected_code,
    expected_status,
):

    error = exception_class()

    assert error.error_code == expected_code
    assert error.status_code == expected_status
    assert isinstance(error, ApplicationError)


def test_file_exception_inheritance():

    with pytest.raises(FileValidationError):

        raise UnsupportedFileTypeError()


def test_conflict_exception_inheritance():

    with pytest.raises(ConflictError):

        raise DuplicateResourceError()


def test_ai_exception_inheritance():

    with pytest.raises(AIProviderError):

        raise AIResponseError()


def test_application_exception_inheritance():

    with pytest.raises(ApplicationError):

        raise EmptyFileError()


def test_exception_chaining():

    original_error = ValueError("Internal failure")

    with pytest.raises(DatabaseOperationError) as error:

        try:
            raise original_error

        except ValueError as exc:
            raise DatabaseOperationError() from exc

    assert error.value.__cause__ is original_error
