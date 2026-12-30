
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

from docx import Document
from openpyxl import Workbook
import pymupdf
import pytest

from backend.core.exceptions import (
    FileStorageError,
    ResourceNotFoundError,
)

from backend.schemas.project import ProjectCreate

from backend.schemas.rfp_document import (
    RFPDocumentUpload,
    RFPDocumentDownload,
    RFPDocumentIntegrityResponse,
)

from backend.services.project_service import (
    ProjectService,
)

from backend.services.rfp_document_service import (
    RFPDocumentService,
)

from backend.services.file_storage_service import (
    FileStorageService,
)


pytestmark = pytest.mark.integration


# ==================================================
# Generate genuine PDF content
# ==================================================


@pytest.fixture
def pdf_content():

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "Enterprise Storage Procurement RFP",
        )

        page.insert_text(
            (72, 100),
            "Minimum usable capacity: 100 TB",
        )

        page.insert_text(
            (72, 125),
            "Minimum warranty: 5 years",
        )

        return document.tobytes()


# ==================================================
# Temporary storage
# ==================================================


@pytest.fixture
def storage_service(tmp_path):

    return FileStorageService(
        upload_dir=tmp_path / "uploads",
    )


# ==================================================
# Project service
# ==================================================


@pytest.fixture
def project_service(test_session_factory):

    return ProjectService(
        session_factory=test_session_factory,
    )


# ==================================================
# Document service
# ==================================================


@pytest.fixture
def document_service(
    test_session_factory,
    storage_service,
):

    return RFPDocumentService(
        session_factory=test_session_factory,
        file_storage_service=storage_service,
    )


# ==================================================
# Test project
# ==================================================


@pytest.fixture
def project(project_service):

    return project_service.create_project(
        ProjectCreate(
            name="Document Retrieval Test",
            customer_name="Synthetic Test Customer",
            rfp_reference=f"RETRIEVAL-{uuid4().hex}",
        )
    )


# ==================================================
# Upload genuine document
# ==================================================


@pytest.fixture
def uploaded_document(
    document_service,
    project,
    pdf_content,
):

    return document_service.upload_document(
        RFPDocumentUpload(
            project_id=project.id,
            file_name="Enterprise_Storage_RFP.pdf",
            content=pdf_content,
        )
    )


# ==================================================
# Retrieve physical file path
# ==================================================


@pytest.fixture
def physical_file(
    uploaded_document,
    tmp_path,
):

    path = (
        tmp_path
        / "uploads"
        / "rfp"
        / str(uploaded_document.project_id)
        / f"{uploaded_document.id}.pdf"
    )

    assert path.is_file()

    return path


# ==================================================
# Helper: modify content without changing size
# ==================================================


def modify_same_size(path):

    original_content = path.read_bytes()

    modified_content = bytearray(
        original_content
    )

    modified_content[-1] ^= 1

    modified_content = bytes(
        modified_content
    )

    assert len(modified_content) == len(
        original_content
    )

    assert modified_content != original_content

    path.write_bytes(
        modified_content
    )


# ==================================================
# Test 1: Download original document
# ==================================================


@pytest.mark.parametrize("extension, factory, subtype", [
    ("docx", Document, "wordprocessingml.document"),
    ("xlsx", Workbook, "spreadsheetml.sheet"),
])
def test_office_round_trip(document_service, project, extension, factory, subtype):
    buffer = BytesIO()
    factory().save(buffer)
    content = buffer.getvalue()
    uploaded = document_service.upload_document(RFPDocumentUpload(
        project_id=project.id, file_name=f"sample.{extension}", content=content,
    ))
    result = document_service.download_document(uploaded.id)
    assert result.file_type == extension
    assert result.mime_type == "application/vnd.openxmlformats-officedocument." + subtype
    assert result.content == content
    assert result.file_size == len(content)
    assert uploaded.file_hash == sha256(content).hexdigest()


@pytest.mark.parametrize("extension, content, mime", [
    ("txt", b"\xef\xbb\xbfCapacity\r\n", "text/plain"),
    ("csv", b'name,value\r\n"disk,storage",42', "text/csv"),
])
def test_text_round_trip(document_service, project, extension, content, mime):
    uploaded = document_service.upload_document(RFPDocumentUpload(
        project_id=project.id, file_name=f"sample.{extension}", content=content,
    ))
    result = document_service.download_document(uploaded.id)
    assert result.content == content
    assert result.file_type == extension
    assert result.mime_type == mime
    assert result.file_size == len(content)
    assert uploaded.file_hash == sha256(content).hexdigest()


def test_download_original_document(
    document_service,
    uploaded_document,
    pdf_content,
):

    result = document_service.download_document(
        uploaded_document.id
    )

    assert isinstance(
        result,
        RFPDocumentDownload,
    )

    assert result.document_id == uploaded_document.id

    assert result.content == pdf_content

    assert sha256(
        result.content
    ).hexdigest() == uploaded_document.file_hash


# ==================================================
# Test 2: Download metadata
# ==================================================


def test_download_document_metadata(
    document_service,
    uploaded_document,
    pdf_content,
):

    result = document_service.download_document(
        uploaded_document.id
    )

    assert result.file_name == (
        "Enterprise_Storage_RFP.pdf"
    )

    assert result.file_type == "pdf"

    assert result.mime_type == "application/pdf"

    assert result.file_size == len(
        pdf_content
    )


# ==================================================
# Test 3: Missing database record
# ==================================================


def test_download_nonexistent_document(
    document_service,
):

    with pytest.raises(ResourceNotFoundError):

        document_service.download_document(
            uuid4()
        )


# ==================================================
# Test 4: Missing physical document
# ==================================================


def test_download_missing_physical_file(
    document_service,
    uploaded_document,
    physical_file,
):

    physical_file.unlink()

    with pytest.raises(ResourceNotFoundError):

        document_service.download_document(
            uploaded_document.id
        )


# ==================================================
# Test 5: File size mismatch
# ==================================================


def test_download_modified_file_size(
    document_service,
    uploaded_document,
    physical_file,
):

    with physical_file.open("ab") as file:

        file.write(
            b"Modified document content"
        )

    with pytest.raises(
        FileStorageError,
        match="size does not match",
    ):

        document_service.download_document(
            uploaded_document.id
        )


# ==================================================
# Test 6: Hash mismatch with same file size
# ==================================================


def test_download_modified_same_size(
    document_service,
    uploaded_document,
    physical_file,
):

    modify_same_size(
        physical_file
    )

    with pytest.raises(
        FileStorageError,
        match="content has changed",
    ):

        document_service.download_document(
            uploaded_document.id
        )


# ==================================================
# Test 7: Successful integrity verification
# ==================================================


def test_verify_original_document(
    document_service,
    uploaded_document,
):

    result = (
        document_service.verify_document_integrity(
            uploaded_document.id
        )
    )

    assert isinstance(
        result,
        RFPDocumentIntegrityResponse,
    )

    assert result.document_id == uploaded_document.id

    assert result.file_exists is True

    assert result.is_valid is True

    assert (
        result.expected_hash
        == uploaded_document.file_hash
    )


# ==================================================
# Test 8: Missing physical file
# ==================================================


def test_verify_missing_physical_file(
    document_service,
    uploaded_document,
    physical_file,
):

    physical_file.unlink()

    result = (
        document_service.verify_document_integrity(
            uploaded_document.id
        )
    )

    assert result.file_exists is False

    assert result.is_valid is False


# ==================================================
# Test 9: Modified file size
# ==================================================


def test_verify_modified_file_size(
    document_service,
    uploaded_document,
    physical_file,
):

    with physical_file.open("ab") as file:

        file.write(
            b"Additional content"
        )

    result = (
        document_service.verify_document_integrity(
            uploaded_document.id
        )
    )

    assert result.file_exists is True

    assert result.is_valid is False

    assert "size" in result.message.lower()


# ==================================================
# Test 10: Modified content with same size
# ==================================================


def test_verify_modified_same_size(
    document_service,
    uploaded_document,
    physical_file,
):

    modify_same_size(
        physical_file
    )

    result = (
        document_service.verify_document_integrity(
            uploaded_document.id
        )
    )

    assert result.file_exists is True

    assert result.is_valid is False

    assert "content" in result.message.lower()


# ==================================================
# Test 11: Missing database record
# ==================================================


def test_verify_nonexistent_document(
    document_service,
):

    with pytest.raises(ResourceNotFoundError):

        document_service.verify_document_integrity(
            uuid4()
        )


# ==================================================
# Test 12: Archived project download
# ==================================================


def test_download_archived_project_document(
    project_service,
    document_service,
    project,
    uploaded_document,
    pdf_content,
):

    archived_project = (
        project_service.archive_project(
            project.id
        )
    )

    assert archived_project.status == "archived"

    result = document_service.download_document(
        uploaded_document.id
    )

    assert result.content == pdf_content


# ==================================================
# Test 13: Integrity verification storage failure
# ==================================================


def test_verify_storage_access_failure(
    document_service,
    storage_service,
    uploaded_document,
    monkeypatch,
):

    def fail_storage_access(*args, **kwargs):

        raise FileStorageError(
            "Simulated storage access failure"
        )

    monkeypatch.setattr(
        storage_service,
        "get_file_size",
        fail_storage_access,
    )

    with pytest.raises(
        FileStorageError,
        match="Simulated storage access failure",
    ):

        document_service.verify_document_integrity(
            uploaded_document.id
        )


# ==================================================
# Test 14: Download storage failure
# ==================================================


def test_download_storage_access_failure(
    document_service,
    storage_service,
    uploaded_document,
    monkeypatch,
):

    def fail_storage_access(*args, **kwargs):

        raise FileStorageError(
            "Simulated storage access failure"
        )

    monkeypatch.setattr(
        storage_service,
        "read_file",
        fail_storage_access,
    )

    with pytest.raises(
        FileStorageError,
        match="Simulated storage access failure",
    ):

        document_service.download_document(
            uploaded_document.id
        )


def test_pptx_round_trip(document_service, project, pptx_content):
    document = document_service.upload_document(RFPDocumentUpload(
        project_id=project.id, file_name="sample.PPTX", content=pptx_content,
    ))
    result = document_service.download_document(document.id)
    assert result.content == pptx_content
    assert result.file_type == "pptx"
    assert result.mime_type == "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    assert result.file_size == len(pptx_content)
    assert document.file_hash == sha256(pptx_content).hexdigest()


def test_image_round_trip(document_service, project, image_upload):
    extension, content, mime = image_upload
    document = document_service.upload_document(RFPDocumentUpload(
        project_id=project.id, file_name=f"sample.{extension.upper()}", content=content,
    ))
    result = document_service.download_document(document.id)
    assert result.content == content
    assert result.file_type == extension
    assert result.mime_type == mime
    assert result.file_size == len(content)
    assert document.file_hash == sha256(content).hexdigest()
