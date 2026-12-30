"""Regression checks for shared Office paths and deferred upload types."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from backend.core.exceptions import FileValidationError, UnsupportedFileTypeError
from backend.services.file_validation_service import FileValidationService


@pytest.mark.parametrize("extension", ["docx", "xlsx", "pptx"])
@pytest.mark.parametrize("extra, message", [
    ("folder\\part.xml", "unsafe paths"),
    ("folder//part.xml", "unsafe paths"),
    ("folder/./part.xml", "unsafe paths"),
    ("folder/../part.xml", "unsafe paths"),
    ("FOLDER/PART.xml", "duplicate entries"),
    ("folder/part.xml/", "duplicate entries"),
])
def test_ambiguous_office_parts(extension, extra, message):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("folder/", b"")
        archive.writestr("folder/part.xml", b"<part/>")
        # Windows ZipInfo normalizes backslashes when writing. Substitute
        # equal-length bytes in both headers after closing the archive.
        archive.writestr(extra.replace("\\", "|"), b"")
    content = data.getvalue().replace(b"folder|part.xml", b"folder\\part.xml")
    with pytest.raises(FileValidationError, match=message):
        FileValidationService().validate("sample." + extension, content)


@pytest.mark.parametrize("extension", [
    "html", "htm", "eml", "msg", "zip", "rar", "7z", "doc", "xls", "ppt",
    "docm", "xlsm", "pptm", "svg", "exe",
])
def test_deferred_extensions_remain_blocked(extension):
    with pytest.raises(UnsupportedFileTypeError):
        FileValidationService().validate("sample." + extension.upper(), b"sample")
