
from hashlib import sha256
from uuid import uuid4

import pytest

from backend.models.project import Project
from backend.models.rfp_document import RFPDocument

from backend.repositories.project_repository import (
    ProjectRepository,
)

from backend.repositories.rfp_document_repository import (
    RFPDocumentRepository,
)


pytestmark = pytest.mark.integration


# ==================================================
# Fixtures
# ==================================================


@pytest.fixture
def project_repository(db_session):

    return ProjectRepository(db_session)


@pytest.fixture
def document_repository(db_session):

    return RFPDocumentRepository(db_session)


@pytest.fixture
def project(project_repository):

    return project_repository.add(
        Project(
            name="RFP Repository Enhancement Test",
            customer_name="Integration Test Customer",
            status="draft",
        )
    )


@pytest.fixture
def document_factory(document_repository):

    def create_document(
        project_id,
        status="uploaded",
    ):

        document_id = uuid4()

        content = (
            f"Synthetic document {document_id}"
        ).encode("utf-8")

        document = RFPDocument(
            id=document_id,
            project_id=project_id,
            file_name=f"{document_id}.pdf",
            file_path=(
                f"rfp/{project_id}/{document_id}.pdf"
            ),
            file_type="pdf",
            file_size=len(content),
            file_hash=sha256(content).hexdigest(),
            status="uploaded",
        )

        document_repository.add(document)

        if status != "uploaded":

            error_message = (
                "Synthetic processing failure"
                if status == "failed"
                else None
            )

            document_repository.update_status(
                document_id=document.id,
                status=status,
                error_message=error_message,
            )

        return document

    return create_document


# ==================================================
# Row-level locking tests
# ==================================================


def test_get_for_update(
    project,
    document_repository,
    document_factory,
):

    document = document_factory(
        project.id
    )

    result = document_repository.get_for_update(
        document.id
    )

    assert result is not None

    assert result.id == document.id

    assert result.project_id == project.id


def test_get_for_update_missing_document(
    document_repository,
):

    result = document_repository.get_for_update(
        uuid4()
    )

    assert result is None


# ==================================================
# Document count tests
# ==================================================


def test_count_by_status(
    project,
    document_repository,
    document_factory,
):

    document_factory(
        project.id,
        "uploaded",
    )

    document_factory(
        project.id,
        "uploaded",
    )

    document_factory(
        project.id,
        "processed",
    )

    assert document_repository.count_by_status(
        project.id,
        "uploaded",
    ) == 2

    assert document_repository.count_by_status(
        project.id,
        "processed",
    ) == 1


def test_count_by_status_no_matches(
    project,
    document_repository,
):

    result = document_repository.count_by_status(
        project.id,
        "failed",
    )

    assert result == 0


def test_count_by_invalid_status(
    project,
    document_repository,
):

    with pytest.raises(ValueError):

        document_repository.count_by_status(
            project.id,
            "deleted",
        )


# ==================================================
# Document status summary tests
# ==================================================


def test_get_status_summary(
    project,
    document_repository,
    document_factory,
):

    statuses = [
        "uploaded",
        "uploaded",
        "processing",
        "processed",
        "processed",
        "processed",
        "failed",
    ]

    for status in statuses:

        document_factory(
            project.id,
            status,
        )

    summary = document_repository.get_status_summary(
        project.id
    )

    assert summary == {
        "uploaded": 2,
        "processing": 1,
        "processed": 3,
        "failed": 1,
    }

    assert sum(summary.values()) == 7


def test_empty_project_status_summary(
    project,
    document_repository,
):

    summary = document_repository.get_status_summary(
        project.id
    )

    assert summary == {
        "uploaded": 0,
        "processing": 0,
        "processed": 0,
        "failed": 0,
    }


# ==================================================
# Project isolation test
# ==================================================


def test_document_statistics_project_isolation(
    project,
    project_repository,
    document_repository,
    document_factory,
):

    other_project = project_repository.add(
        Project(
            name="Another Customer Project",
            customer_name="Another Test Customer",
            status="draft",
        )
    )

    document_factory(
        project.id,
        "uploaded",
    )

    document_factory(
        project.id,
        "processed",
    )

    for _ in range(3):

        document_factory(
            other_project.id,
            "processed",
        )

    document_factory(
        other_project.id,
        "failed",
    )

    first_summary = (
        document_repository.get_status_summary(
            project.id
        )
    )

    second_summary = (
        document_repository.get_status_summary(
            other_project.id
        )
    )

    assert first_summary == {
        "uploaded": 1,
        "processing": 0,
        "processed": 1,
        "failed": 0,
    }

    assert second_summary == {
        "uploaded": 0,
        "processing": 0,
        "processed": 3,
        "failed": 1,
    }

    assert document_repository.count_by_status(
        project.id,
        "processed",
    ) == 1

    assert document_repository.count_by_status(
        other_project.id,
        "processed",
    ) == 3


# ==================================================
# Filtered pagination test
# ==================================================


def test_filtered_document_pagination(
    project,
    document_repository,
    document_factory,
):

    for _ in range(5):

        document_factory(
            project.id,
            "processed",
        )

    document_factory(
        project.id,
        "uploaded",
    )

    first_page = document_repository.get_by_status(
        project_id=project.id,
        status="processed",
        offset=0,
        limit=2,
    )

    second_page = document_repository.get_by_status(
        project_id=project.id,
        status="processed",
        offset=2,
        limit=2,
    )

    third_page = document_repository.get_by_status(
        project_id=project.id,
        status="processed",
        offset=4,
        limit=2,
    )

    total = document_repository.count_by_status(
        project.id,
        "processed",
    )

    assert total == 5

    assert len(first_page) == 2

    assert len(second_page) == 2

    assert len(third_page) == 1

    all_documents = (
        first_page
        + second_page
        + third_page
    )

    all_ids = {
        document.id
        for document in all_documents
    }

    assert len(all_ids) == 5

    assert all(
        document.status == "processed"
        for document in all_documents
    )
