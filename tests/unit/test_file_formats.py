from typing import get_args

import pytest

from backend.core.exceptions import UnsupportedFileTypeError
from backend.core.file_formats import FileType, MIME_TYPES, UPLOAD_TYPES
from backend.schemas.file import ValidatedFile
from backend.schemas.rfp_document import RFPFileType
from backend.services.file_storage_service import FileStorageService
from backend.services.file_validation_service import FileValidationService
from backend.services.oem_document_service import OEMDocumentService
from backend.services.rfp_document_service import RFPDocumentService


def test_format_policy_consistency():
    assert set(get_args(FileType)) == UPLOAD_TYPES == {"pdf", "docx", "xlsx", "txt", "csv", "pptx", "png", "jpg", "jpeg", "tif", "tiff"}
    assert ValidatedFile.model_fields["file_type"].annotation == RFPFileType == FileType
    assert FileStorageService.SUPPORTED_TYPES == UPLOAD_TYPES
    assert OEMDocumentService.MIME_TYPES is RFPDocumentService.MIME_TYPES is MIME_TYPES
    with pytest.raises(TypeError):
        MIME_TYPES["pdf"] = "text/plain"


@pytest.mark.parametrize("extension", sorted(UPLOAD_TYPES))
def test_format_dispatch(extension, monkeypatch):
    from unittest.mock import Mock
    content = b"synthetic"
    validator = Mock()
    monkeypatch.setattr(FileValidationService, "_validate_" + extension, validator)
    result = FileValidationService().validate("sample." + extension, content)
    validator.assert_called_once_with(content)
    assert result.mime_type == MIME_TYPES[extension]


def test_missing_validator_fails_closed(monkeypatch):
    service = FileValidationService()
    monkeypatch.setattr(service, "SUPPORTED_TYPES", {"xyz": "text/plain"})
    with pytest.raises(UnsupportedFileTypeError):
        service.validate("sample.xyz", b"sample")
