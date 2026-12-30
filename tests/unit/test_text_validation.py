import pytest

from backend.core.exceptions import FileValidationError
from backend.services import text_validation
from backend.services.file_validation_service import FileValidationService


@pytest.mark.parametrize("extension", ["txt", "csv"])
@pytest.mark.parametrize("content", [
    b"\xef\xbb\xbf \t", b"a,b\nbad,\xff", b"a,b\nx,\x00", b"%PDF-1.7",
    b"x" * 65537,
])
def test_invalid_text(extension, content):
    with pytest.raises(FileValidationError):
        FileValidationService().validate("file." + extension, content)


@pytest.mark.parametrize("content", [
    b"one", b"a,b\nc", b",", b'a,"open', b'a,"closed"x', b"," * 256,
    b"a," + b"x" * 32769, b"a,=1", b"a,\t@cmd", b'a," +SUM(1,2)"', b"a,-1+1",
])
def test_invalid_csv(content):
    with pytest.raises(FileValidationError):
        FileValidationService().validate("file.csv", content)


@pytest.mark.parametrize("limit", ["MAX_LINES", "MAX_ROWS"])
def test_record_limits(limit, monkeypatch):
    monkeypatch.setattr(text_validation, limit, 1)
    with pytest.raises(FileValidationError):
        FileValidationService().validate("file.csv", b"a,b\nc,d")


def test_utf8_documents():
    service = FileValidationService()
    service.validate("file.TXT", "\u0928\u092e\u0938\u094d\u0924\u0947".encode())
    service.validate("file.CSV", b'\xef\xbb\xbf"one,\ntwo",-1.5\r\n"say ""hi""",+2')
