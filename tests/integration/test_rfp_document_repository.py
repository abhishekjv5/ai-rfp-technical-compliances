
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import Project, RFPDocument
from backend.repositories import (
    ProjectRepository,
    RFPDocumentRepository,
)


pytestmark = pytest.mark.integration


@pytest.fixture
def project_repository(
    db_session: Session,
) -> ProjectRepository:

    return ProjectRepository(db_session)


@pytest.fixture
def rfp_repository(
    db_session: Session,
) -> RFPDocumentRepository:

    return RFPDocumentRepository(db_session)


@pytest.fixture
def sample_project(project_repository):

    return project_repository.add(
        Project(
            name="Enterprise Infrastructure Procurement",
            customer_name="Test Enterprise Customer",
            rfp_reference=f"RFP-{uuid4().hex[:12]}",
        )
    )


def create_rfp_document(
    project_id,
    file_name="customer_rfp.pdf",
    file_hash=None,
    status="uploaded",
):

    if file_hash is None:
        file_hash = hashlib.sha256(
            uuid4().bytes
        ).hexdigest()

    return RFPDocument(
        project_id=project_id,
        file_name=file_name,
        file_path=f"uploads/rfp/{file_name}",
        file_type="pdf",
        file_size=102400,
        file_hash=file_hash,
        status=status,
    )


@pytest.fixture
def sample_document(
    rfp_repository,
    sample_project,
):

    return rfp_repository.add(
        create_rfp_document(sample_project.id)
    )


def test_create_rfp_document(
    sample_document,
    sample_project,
):

    assert sample_document.id is not None
    assert sample_document.project_id == sample_project.id
    assert sample_document.file_name == "customer_rfp.pdf"
    assert sample_document.file_size == 102400
    assert len(sample_document.file_hash) == 64
    assert sample_document.uploaded_at is not None


def test_default_document_status(
    rfp_repository,
    sample_project,
):

    document = RFPDocument(
        project_id=sample_project.id,
        file_name="default_status.pdf",
        file_path="uploads/rfp/default_status.pdf",
        file_type="pdf",
        file_size=1024,
        file_hash=hashlib.sha256(
            uuid4().bytes
        ).hexdigest(),
    )

    document = rfp_repository.add(document)

    assert document.status == "uploaded"
    assert document.processed_at is None
    assert document.error_message is None


def test_get_document_by_id(
    rfp_repository,
    sample_document,
):

    document = rfp_repository.get_by_id(
        sample_document.id
    )

    assert document is not None
    assert document.id == sample_document.id


def test_get_nonexistent_document(rfp_repository):

    assert rfp_repository.get_by_id(uuid4()) is None


def test_get_documents_by_project(
    rfp_repository,
    sample_project,
    sample_document,
):

    documents = rfp_repository.get_by_project(
        sample_project.id
    )

    assert sample_document.id in {
        document.id for document in documents
    }

    assert all(
        document.project_id == sample_project.id
        for document in documents
    )


def test_get_document_by_file_hash(
    rfp_repository,
    sample_project,
    sample_document,
):

    document = rfp_repository.get_by_file_hash(
        sample_project.id,
        sample_document.file_hash,
    )

    assert document is not None
    assert document.id == sample_document.id


def test_duplicate_file_hash_rejected(
    db_session,
    rfp_repository,
    sample_project,
    sample_document,
):

    duplicate_document = create_rfp_document(
        project_id=sample_project.id,
        file_name="duplicate_rfp.pdf",
        file_hash=sample_document.file_hash,
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            rfp_repository.add(duplicate_document)

    original = rfp_repository.get_by_file_hash(
        sample_project.id,
        sample_document.file_hash,
    )

    assert original is not None
    assert original.id == sample_document.id


def test_same_file_allowed_in_different_projects(
    project_repository,
    rfp_repository,
    sample_document,
):

    second_project = project_repository.add(
        Project(
            name="Second Procurement Project",
            customer_name="Second Customer",
        )
    )

    second_document = rfp_repository.add(
        create_rfp_document(
            project_id=second_project.id,
            file_hash=sample_document.file_hash,
        )
    )

    assert second_document.id != sample_document.id

    assert (
        second_document.file_hash
        == sample_document.file_hash
    )

    assert (
        second_document.project_id
        != sample_document.project_id
    )


def test_get_documents_by_status(
    rfp_repository,
    sample_project,
    sample_document,
):

    documents = rfp_repository.get_by_status(
        sample_project.id,
        "uploaded",
    )

    assert sample_document.id in {
        document.id for document in documents
    }

    assert all(
        document.status == "uploaded"
        for document in documents
    )


def test_update_document_to_processing(
    rfp_repository,
    sample_document,
):

    document = rfp_repository.update_status(
        sample_document.id,
        "processing",
    )

    assert document is not None
    assert document.status == "processing"
    assert document.processed_at is None


def test_update_document_to_processed(
    rfp_repository,
    sample_document,
):

    rfp_repository.update_status(
        sample_document.id,
        "processing",
    )

    document = rfp_repository.update_status(
        sample_document.id,
        "processed",
    )

    assert document.status == "processed"
    assert document.processed_at is not None
    assert document.error_message is None


def test_update_document_to_failed(
    rfp_repository,
    sample_document,
):

    document = rfp_repository.update_status(
        sample_document.id,
        "failed",
        error_message="Unable to extract PDF text",
    )

    assert document.status == "failed"

    assert document.error_message == (
        "Unable to extract PDF text"
    )

    assert document.processed_at is None


def test_failed_status_requires_error_message(
    rfp_repository,
    sample_document,
):

    with pytest.raises(ValueError):

        rfp_repository.update_status(
            sample_document.id,
            "failed",
        )


def test_nonfailed_status_rejects_error_message(
    rfp_repository,
    sample_document,
):

    with pytest.raises(ValueError):

        rfp_repository.update_status(
            sample_document.id,
            "processed",
            error_message="Unexpected error",
        )


def test_invalid_document_status(
    rfp_repository,
    sample_document,
):

    with pytest.raises(ValueError):

        rfp_repository.update_status(
            sample_document.id,
            "invalid_status",
        )


def test_update_nonexistent_document(rfp_repository):

    result = rfp_repository.update_status(
        uuid4(),
        "processing",
    )

    assert result is None


def test_count_documents_by_project(
    rfp_repository,
    sample_project,
):

    initial_count = rfp_repository.count_by_project(
        sample_project.id
    )

    for index in range(3):

        rfp_repository.add(
            create_rfp_document(
                project_id=sample_project.id,
                file_name=f"rfp_{index}.pdf",
            )
        )

    assert rfp_repository.count_by_project(
        sample_project.id
    ) == initial_count + 3


def test_get_pending_documents(
    rfp_repository,
    sample_document,
):

    documents = rfp_repository.get_pending_documents(
        limit=100
    )

    assert sample_document.id in {
        document.id for document in documents
    }

    assert all(
        document.status == "uploaded"
        for document in documents
    )


def test_project_document_isolation(
    project_repository,
    rfp_repository,
    sample_project,
    sample_document,
):

    second_project = project_repository.add(
        Project(
            name="Independent Procurement",
            customer_name="Independent Customer",
        )
    )

    second_document = rfp_repository.add(
        create_rfp_document(second_project.id)
    )

    documents = rfp_repository.get_by_project(
        sample_project.id
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert second_document.id not in document_ids


def test_document_pagination(
    rfp_repository,
    sample_project,
):

    for index in range(3):

        rfp_repository.add(
            create_rfp_document(
                project_id=sample_project.id,
                file_name=f"pagination_{index}.pdf",
            )
        )

    first_page = rfp_repository.get_by_project(
        sample_project.id,
        offset=0,
        limit=2,
    )

    second_page = rfp_repository.get_by_project(
        sample_project.id,
        offset=2,
        limit=2,
    )

    assert len(first_page) == 2
    assert len(second_page) == 1

    assert {
        document.id for document in first_page
    }.isdisjoint({
        document.id for document in second_page
    })
