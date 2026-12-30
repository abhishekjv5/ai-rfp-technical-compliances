
import hashlib
import zipfile

from io import BytesIO

import pymupdf
import pytest

from docx import Document
from openpyxl import Workbook

from backend.core.exceptions import (
    EmptyFileError,
    FileSizeLimitError,
    FileValidationError,
    UnsupportedFileTypeError,
)

from backend.schemas.file import ValidatedFile

from backend.services.file_validation_service import (
    FileValidationService,
)


pytestmark = pytest.mark.unit


# ==================================================
# Fixtures and helper functions
# ==================================================


@pytest.fixture
def service():

    return FileValidationService()


@pytest.fixture(scope="module")
def pdf_content():

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "Minimum 500 TB usable storage capacity.",
        )

        return document.tobytes()


@pytest.fixture(scope="module")
def docx_content():

    document = Document()

    document.add_heading(
        "Technical Specifications",
        level=1,
    )

    document.add_paragraph(
        "Minimum 25 GbE connectivity."
    )

    buffer = BytesIO()

    document.save(buffer)

    return buffer.getvalue()


@pytest.fixture(scope="module")
def xlsx_content():

    workbook = Workbook()

    try:

        sheet = workbook.active

        sheet.append([
            "Requirement",
            "Specification",
        ])

        sheet.append([
            "Storage Capacity",
            "500 TB",
        ])

        buffer = BytesIO()

        workbook.save(buffer)

        return buffer.getvalue()

    finally:

        workbook.close()


def create_zip(entries, compression=zipfile.ZIP_DEFLATED):

    buffer = BytesIO()

    with zipfile.ZipFile(
        buffer,
        mode="w",
        compression=compression,
    ) as archive:

        for name, content in entries.items():

            archive.writestr(name, content)

    return buffer.getvalue()


# ==================================================
# Valid document tests
# ==================================================


def test_valid_pdf(service, pdf_content):

    result = service.validate(
        "customer_rfp.pdf",
        pdf_content,
    )

    assert isinstance(result, ValidatedFile)
    assert result.file_name == "customer_rfp.pdf"
    assert result.file_type == "pdf"
    assert result.file_size == len(pdf_content)
    assert result.mime_type == "application/pdf"


def test_valid_docx(service, docx_content):

    result = service.validate(
        "datasheet.docx",
        docx_content,
    )

    assert result.file_type == "docx"
    assert result.file_size == len(docx_content)

    assert result.mime_type == (
        "application/vnd.openxmlformats-"
        "officedocument.wordprocessingml.document"
    )


def test_valid_xlsx(service, xlsx_content):

    result = service.validate(
        "compliance.xlsx",
        xlsx_content,
    )

    assert result.file_type == "xlsx"
    assert result.file_size == len(xlsx_content)

    assert result.mime_type == (
        "application/vnd.openxmlformats-"
        "officedocument.spreadsheetml.sheet"
    )


def test_uppercase_extension(service, pdf_content):

    result = service.validate(
        "CUSTOMER_RFP.PDF",
        pdf_content,
    )

    assert result.file_type == "pdf"
    assert result.file_name == "CUSTOMER_RFP.PDF"


def test_filename_with_spaces(service, pdf_content):

    result = service.validate(
        "Enterprise Storage RFP.pdf",
        pdf_content,
    )

    assert result.file_name == (
        "Enterprise Storage RFP.pdf"
    )


# ==================================================
# Filename validation tests
# ==================================================


@pytest.mark.parametrize(
    "file_name",
    [
        "",
        "   ",
        "../customer.pdf",
        "..\\customer.pdf",
        "C:\\customer.pdf",
        "/customer.pdf",
        "customer?.pdf",
        "customer*.pdf",
        "customer\x00.pdf",
        ".hidden.pdf",
        "customer.pdf.",
        " customer.pdf",
        "customer.pdf ",
        "CON.pdf",
        "NUL.pdf",
        "COM1.pdf",
        "LPT1.pdf",
    ],
)
def test_invalid_filename(
    service,
    pdf_content,
    file_name,
):

    with pytest.raises(FileValidationError):

        service.validate(
            file_name,
            pdf_content,
        )


def test_filename_too_long(service, pdf_content):

    file_name = "a" * 256 + ".pdf"

    with pytest.raises(
        FileValidationError,
        match="length",
    ):

        service.validate(
            file_name,
            pdf_content,
        )


@pytest.mark.parametrize(
    "file_name",
    [
        "program.exe",
        "document.doc",
        "spreadsheet.xls",
        "document.docm",
        "spreadsheet.xlsm",
        "document.rtf",
        "document.zip",
        "document",
    ],
)
def test_unsupported_file_type(
    service,
    pdf_content,
    file_name,
):

    with pytest.raises(UnsupportedFileTypeError):

        service.validate(
            file_name,
            pdf_content,
        )


# ==================================================
# File size and content tests
# ==================================================


def test_empty_file(service):

    with pytest.raises(EmptyFileError):

        service.validate(
            "empty.pdf",
            b"",
        )


def test_oversized_file():

    service = FileValidationService(
        max_upload_size_mb=1,
    )

    content = b"X" * (1024 * 1024 + 1)

    with pytest.raises(FileSizeLimitError):

        service.validate(
            "large.pdf",
            content,
        )


def test_invalid_content_type(service):

    with pytest.raises(
        FileValidationError,
        match="bytes",
    ):

        service.validate(
            "customer.pdf",
            "This is a string, not bytes.",
        )


# ==================================================
# PDF validation tests
# ==================================================


def test_fake_pdf_signature(service):

    with pytest.raises(FileValidationError):

        service.validate(
            "fake.pdf",
            b"MZ fake executable content",
        )


def test_corrupted_pdf(service):

    with pytest.raises(FileValidationError):

        service.validate(
            "corrupted.pdf",
            b"%PDF-1.7\nInvalid PDF content",
        )


def test_password_protected_pdf(service):

    with pymupdf.open() as document:

        document.new_page()

        content = document.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="test-owner-password",
            user_pw="test-user-password",
        )

    with pytest.raises(
        FileValidationError,
        match="Password-protected",
    ):

        service.validate(
            "protected.pdf",
            content,
        )


# ==================================================
# Office document validation tests
# ==================================================


def test_fake_docx(service):

    with pytest.raises(FileValidationError):

        service.validate(
            "fake.docx",
            b"Invalid Word document",
        )


def test_fake_xlsx(service):

    with pytest.raises(FileValidationError):

        service.validate(
            "fake.xlsx",
            b"Invalid Excel workbook",
        )


def test_docx_renamed_to_xlsx(
    service,
    docx_content,
):

    with pytest.raises(FileValidationError):

        service.validate(
            "renamed.xlsx",
            docx_content,
        )


def test_xlsx_renamed_to_docx(
    service,
    xlsx_content,
):

    with pytest.raises(FileValidationError):

        service.validate(
            "renamed.docx",
            xlsx_content,
        )


def test_invalid_office_structure(service):

    content = create_zip({
        "random.txt": "Not an Office document",
    })

    with pytest.raises(
        FileValidationError,
        match="structure",
    ):

        service.validate(
            "invalid.docx",
            content,
        )


def test_corrupted_office_archive(service):

    content = b"PK\x03\x04Invalid ZIP content"

    with pytest.raises(FileValidationError):

        service.validate(
            "corrupted.xlsx",
            content,
        )


# ==================================================
# Office archive security tests
# ==================================================


def test_archive_unsafe_path(service):

    content = create_zip({
        "../unsafe.xml": "Unsafe archive entry",
    })

    with pytest.raises(
        FileValidationError,
        match="unsafe paths",
    ):

        service.validate(
            "unsafe.docx",
            content,
        )


def test_archive_entry_limit():

    service = FileValidationService(
        max_archive_entries=2,
    )

    content = create_zip({
        "file1.xml": "One",
        "file2.xml": "Two",
        "file3.xml": "Three",
    })

    with pytest.raises(
        FileValidationError,
        match="too many entries",
    ):

        service.validate(
            "archive.docx",
            content,
        )


def test_archive_expansion_limit():

    service = FileValidationService(
        max_archive_size_mb=1,
    )

    content = create_zip({
        "large.xml": b"X" * (1024 * 1024 + 1),
    })

    with pytest.raises(
        FileValidationError,
        match="expansion limit",
    ):

        service.validate(
            "large.docx",
            content,
        )


def test_archive_compression_ratio():

    service = FileValidationService(
        max_compression_ratio=5,
    )

    content = create_zip({
        "compressed.xml": b"X" * 10000,
    })

    with pytest.raises(
        FileValidationError,
        match="compression ratio",
    ):

        service.validate(
            "compressed.docx",
            content,
        )


def test_macro_enabled_archive(service):

    content = create_zip({
        "[Content_Types].xml": "<Types/>",
        "_rels/.rels": "<Relationships/>",
        "word/document.xml": "<document/>",
        "word/vbaProject.bin": b"Macro content",
    })

    with pytest.raises(
        FileValidationError,
        match="Macro-enabled",
    ):

        service.validate(
            "macro.docx",
            content,
        )


# ==================================================
# File hashing and metadata tests
# ==================================================


def test_sha256_hash(service, pdf_content):

    result = service.validate(
        "customer.pdf",
        pdf_content,
    )

    expected_hash = hashlib.sha256(
        pdf_content
    ).hexdigest()

    assert result.file_hash == expected_hash
    assert len(result.file_hash) == 64


def test_same_content_different_filename(
    service,
    pdf_content,
):

    first = service.validate(
        "original.pdf",
        pdf_content,
    )

    second = service.validate(
        "renamed.pdf",
        pdf_content,
    )

    assert first.file_hash == second.file_hash


def test_different_content_different_hash(
    service,
    pdf_content,
):

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "Minimum 1000 TB usable capacity.",
        )

        modified_content = document.tobytes()

    first = service.validate(
        "original.pdf",
        pdf_content,
    )

    second = service.validate(
        "modified.pdf",
        modified_content,
    )

    assert first.file_hash != second.file_hash


def test_file_size_mb(service, pdf_content):

    result = service.validate(
        "customer.pdf",
        pdf_content,
    )

    assert result.size_mb == pytest.approx(
        len(pdf_content) / (1024 * 1024)
    )


# ==================================================
# Configuration validation tests
# ==================================================


@pytest.mark.parametrize(
    "configuration",
    [
        {"max_upload_size_mb": 0},
        {"max_filename_length": 0},
        {"max_archive_size_mb": 0},
        {"max_archive_entries": 0},
        {"max_compression_ratio": 0},
        {"max_filename_length": 256},
    ],
)
def test_invalid_configuration(configuration):

    with pytest.raises(ValueError):

        FileValidationService(
            **configuration
        )
