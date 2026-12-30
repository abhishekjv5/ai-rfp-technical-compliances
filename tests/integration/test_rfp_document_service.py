
from uuid import uuid4

import pymupdf
import pytest

from backend.core.exceptions import (
    DuplicateResourceError,
    EmptyFileError,
    InvalidStateError,
    ResourceNotFoundError,
    UnsupportedFileTypeError,
    ValidationError,
)

from backend.schemas.project import (
    ProjectCreate,
    ProjectStatusUpdate,
)

from backend.schemas.rfp_document import (
    RFPDocumentUpload,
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
# Generate genuine PDF
# ==================================================


def generate_pdf(message):

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            message,
        )

        return document.tobytes()


# ==================================================
# Fixtures
# ==================================================


@pytest.fixture
def pdf_content():

    return generate_pdf(
        "Minimum usable storage capacity: 100 TB"
    )


@pytest.fixture
def storage_service(tmp_path):

    return FileStorageService(
        upload_dir=tmp_path / "uploads",
    )


@pytest.fixture
def project_service(test_session_factory):

    return ProjectService(
        session_factory=test_session_factory,
    )


@pytest.fixture
def document_service(
    test_session_factory,
    storage_service,
):

    return RFPDocumentService(
        session_factory=test_session_factory,
        file_storage_service=storage_service,
    )


@pytest.fixture
def project(project_service):

    return project_service.create_project(
        ProjectCreate(
            name="RFP Service Integration Project",
            customer_name="Synthetic Test Customer",
            rfp_reference=f"RFP-TEST-{uuid4().hex}",
        )
    )


# ==================================================
# Helper functions
# ==================================================


def upload(
    service,
    project_id,
    content,
    file_name="Customer_RFP.pdf",
):

    return service.upload_document(
        RFPDocumentUpload(
            project_id=project_id,
            file_name=file_name,
            content=content,
        )
    )


def stored_files(tmp_path):

    return [
        path
        for path in (
            tmp_path / "uploads" / "rfp"
        ).rglob("*")
        if path.is_file()
    ]


# ==================================================
# Test 1: Upload to draft project
# ==================================================


def test_upload_to_draft_project(
    document_service,
    project,
    pdf_content,
):

    result = upload(
        document_service,
        project.id,
        pdf_content,
    )

    assert result.project_id == project.id

    assert result.status == "uploaded"

    assert result.file_type == "pdf"

    assert result.error_message is None

    assert result.processed_at is None


# ==================================================
# Test 2: Upload to in-progress project
# ==================================================


def test_upload_to_in_progress_project(
    project_service,
    document_service,
    project,
    pdf_content,
):

    project_service.change_status(
        project.id,
        ProjectStatusUpdate(
            status="in_progress"
        ),
    )

    result = upload(
        document_service,
        project.id,
        pdf_content,
    )

    assert result.status == "uploaded"


# ==================================================
# Test 3: Reject completed project upload
# ==================================================


def test_reject_completed_project_upload(
    project_service,
    document_service,
    project,
    pdf_content,
    tmp_path,
):

    project_service.change_status(
        project.id,
        ProjectStatusUpdate(
            status="in_progress"
        ),
    )

    project_service.change_status(
        project.id,
        ProjectStatusUpdate(
            status="completed"
        ),
    )

    with pytest.raises(InvalidStateError):

        upload(
            document_service,
            project.id,
            pdf_content,
        )

    assert stored_files(tmp_path) == []


# ==================================================
# Test 4: Reject archived project upload
# ==================================================


def test_reject_archived_project_upload(
    project_service,
    document_service,
    project,
    pdf_content,
    tmp_path,
):

    project_service.archive_project(
        project.id
    )

    with pytest.raises(InvalidStateError):

        upload(
            document_service,
            project.id,
            pdf_content,
        )

    assert stored_files(tmp_path) == []


# ==================================================
# Test 5: Reject nonexistent project
# ==================================================


def test_reject_nonexistent_project(
    document_service,
    pdf_content,
    tmp_path,
):

    with pytest.raises(ResourceNotFoundError):

        upload(
            document_service,
            uuid4(),
            pdf_content,
        )

    assert stored_files(tmp_path) == []


# ==================================================
# Test 6: Reject identical document
# ==================================================


def test_reject_identical_document(
    document_service,
    project,
    pdf_content,
    tmp_path,
):

    original = upload(
        document_service,
        project.id,
        pdf_content,
    )

    with pytest.raises(DuplicateResourceError):

        upload(
            document_service,
            project.id,
            pdf_content,
        )

    assert len(stored_files(tmp_path)) == 1

    result = (
        document_service.list_project_documents(
            project.id
        )
    )

    assert result.total == 1

    assert result.items[0].id == original.id


# ==================================================
# Test 7: Reject renamed identical document
# ==================================================


def test_reject_renamed_identical_document(
    document_service,
    project,
    pdf_content,
    tmp_path,
):

    upload(
        document_service,
        project.id,
        pdf_content,
        "Original_RFP.pdf",
    )

    with pytest.raises(DuplicateResourceError):

        upload(
            document_service,
            project.id,
            pdf_content,
            "Renamed_RFP.pdf",
        )

    assert len(stored_files(tmp_path)) == 1


# ==================================================
# Test 8: Same filename, different content
# ==================================================


def test_allow_same_filename_different_content(
    document_service,
    project,
    pdf_content,
    tmp_path,
):

    first = upload(
        document_service,
        project.id,
        pdf_content,
    )

    revised_content = generate_pdf(
        "Minimum usable storage capacity: 200 TB"
    )

    second = upload(
        document_service,
        project.id,
        revised_content,
    )

    assert first.file_name == second.file_name

    assert first.id != second.id

    assert first.file_hash != second.file_hash

    assert len(stored_files(tmp_path)) == 2


# ==================================================
# Test 9: Same content across different projects
# ==================================================


def test_allow_same_content_different_projects(
    project_service,
    document_service,
    project,
    pdf_content,
    tmp_path,
):

    second_project = (
        project_service.create_project(
            ProjectCreate(
                name="Second Customer Project",
                customer_name="Second Test Customer",
                rfp_reference=f"RFP-{uuid4().hex}",
            )
        )
    )

    first = upload(
        document_service,
        project.id,
        pdf_content,
    )

    second = upload(
        document_service,
        second_project.id,
        pdf_content,
    )

    assert first.file_hash == second.file_hash

    assert first.id != second.id

    assert first.project_id != second.project_id

    assert len(stored_files(tmp_path)) == 2

    assert (
        document_service.list_project_documents(
            project.id
        ).total == 1
    )

    assert (
        document_service.list_project_documents(
            second_project.id
        ).total == 1
    )


# ==================================================
# Test 10: Reject unsupported format
# ==================================================


def test_reject_unsupported_format(
    document_service,
    project,
    tmp_path,
):

    with pytest.raises(UnsupportedFileTypeError):

        upload(
            document_service,
            project.id,
            b"Unsupported text document",
            "requirements.rtf",
        )

    assert stored_files(tmp_path) == []


# ==================================================
# Test 11: Reject empty document
# ==================================================


def test_reject_empty_document(
    document_service,
    project,
    tmp_path,
):

    with pytest.raises(EmptyFileError):

        upload(
            document_service,
            project.id,
            b"",
        )

    assert stored_files(tmp_path) == []


# ==================================================
# Test 12: Retrieve document metadata
# ==================================================


def test_get_document_metadata(
    document_service,
    project,
    pdf_content,
):

    original = upload(
        document_service,
        project.id,
        pdf_content,
    )

    result = document_service.get_document(
        original.id
    )

    assert result == original

    assert "file_path" not in result.model_dump()

    assert "content" not in result.model_dump()


# ==================================================
# Test 13: Retrieve nonexistent document
# ==================================================


def test_get_nonexistent_document(
    document_service,
):

    with pytest.raises(ResourceNotFoundError):

        document_service.get_document(
            uuid4()
        )


# ==================================================
# Test 14: Empty project document list
# ==================================================


def test_empty_project_document_list(
    document_service,
    project,
):

    result = (
        document_service.list_project_documents(
            project.id
        )
    )

    assert result.items == []

    assert result.total == 0

    assert result.has_more is False


# ==================================================
# Test 15: List documents for nonexistent project
# ==================================================


def test_list_nonexistent_project(
    document_service,
):

    with pytest.raises(ResourceNotFoundError):

        document_service.list_project_documents(
            uuid4()
        )


# ==================================================
# Test 16: Document pagination
# ==================================================


def test_document_pagination(
    document_service,
    project,
):

    for index in range(5):

        upload(
            document_service,
            project.id,
            generate_pdf(
                f"Technical requirement {index}"
            ),
            f"RFP_{index}.pdf",
        )

    pages = [
        document_service.list_project_documents(
            project.id,
            offset=offset,
            limit=2,
        )
        for offset in (0, 2, 4)
    ]

    assert [
        len(page.items)
        for page in pages
    ] == [2, 2, 1]

    assert all(
        page.total == 5
        for page in pages
    )

    assert [
        page.has_more
        for page in pages
    ] == [True, True, False]

    document_ids = {
        document.id
        for page in pages
        for document in page.items
    }

    assert len(document_ids) == 5


# ==================================================
# Test 17: Invalid pagination
# ==================================================


@pytest.mark.parametrize(
    "offset,limit",
    [
        (-1, 100),
        (0, 0),
        (0, 1001),
        (True, 100),
        (0, True),
    ],
)
def test_invalid_pagination(
    document_service,
    project,
    offset,
    limit,
):

    with pytest.raises(ValidationError):

        document_service.list_project_documents(
            project.id,
            offset=offset,
            limit=limit,
        )


# ==================================================
# Test 18: Filter uploaded documents
# ==================================================


def test_filter_uploaded_documents(
    document_service,
    project,
    pdf_content,
):

    uploaded = upload(
        document_service,
        project.id,
        pdf_content,
    )

    result = (
        document_service.get_documents_by_status(
            project.id,
            status="uploaded",
        )
    )

    assert result.total == 1

    assert result.items[0].id == uploaded.id


# ==================================================
# Test 19: Filter with no matching documents
# ==================================================


def test_filter_no_matching_documents(
    document_service,
    project,
    pdf_content,
):

    upload(
        document_service,
        project.id,
        pdf_content,
    )

    result = (
        document_service.get_documents_by_status(
            project.id,
            status="processed",
        )
    )

    assert result.total == 0

    assert result.items == []


# ==================================================
# Test 20: Invalid document status
# ==================================================


def test_invalid_document_status(
    document_service,
    project,
):

    with pytest.raises(ValidationError):

        document_service.get_documents_by_status(
            project.id,
            status="unknown",
        )


# ==================================================
# Test 21: Empty document summary
# ==================================================


def test_empty_document_summary(
    document_service,
    project,
):

    result = (
        document_service.get_document_summary(
            project.id
        )
    )

    assert result.total == 0

    assert result.uploaded == 0

    assert result.processing == 0

    assert result.processed == 0

    assert result.failed == 0

    assert result.processing_progress == 0.0


# ==================================================
# Test 22: Document summary after upload
# ==================================================


def test_document_summary_after_upload(
    document_service,
    project,
):

    for index in range(3):

        upload(
            document_service,
            project.id,
            generate_pdf(
                f"Requirement number {index}"
            ),
        )

    result = (
        document_service.get_document_summary(
            project.id
        )
    )

    assert result.total == 3

    assert result.uploaded == 3

    assert result.processing == 0

    assert result.processed == 0

    assert result.failed == 0


# ==================================================
# Test 23: Invalid document UUID
# ==================================================


def test_invalid_document_uuid(
    document_service,
):

    with pytest.raises(ValidationError):

        document_service.get_document(
            "invalid-uuid"
        )


# ==================================================
# Test 24: Invalid upload request
# ==================================================


def test_invalid_upload_request(
    document_service,
):

    with pytest.raises(ValidationError):

        document_service.upload_document(
            None
        )


# ==================================================
# Test 25: Summary for nonexistent project
# ==================================================


def test_summary_nonexistent_project(
    document_service,
):

    with pytest.raises(ResourceNotFoundError):

        document_service.get_document_summary(
            uuid4()
        )
