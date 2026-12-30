
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest

from sqlalchemy import text

from backend.core.exceptions import (
    DatabaseOperationError,
    FileStorageError,
)

from backend.repositories.rfp_document_repository import (
    RFPDocumentRepository,
)

from backend.schemas.project import ProjectCreate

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
# Generate an actual PDF document
# ==================================================


@pytest.fixture
def pdf_content():

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "Enterprise Storage RFP",
        )

        page.insert_text(
            (72, 100),
            "Required usable storage capacity: 100 TB",
        )

        return document.tobytes()


# ==================================================
# Temporary physical storage
# ==================================================


@pytest.fixture
def storage_service(tmp_path):

    return FileStorageService(
        upload_dir=tmp_path / "uploads",
    )


# ==================================================
# RFP document service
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
# Create test project
# ==================================================


@pytest.fixture
def project(test_session_factory):

    service = ProjectService(
        session_factory=test_session_factory,
    )

    return service.create_project(
        ProjectCreate(
            name="RFP Recovery Test Project",
            customer_name="Synthetic Test Customer",
            rfp_reference=f"RECOVERY-{uuid4().hex}",
        )
    )


# ==================================================
# Upload request
# ==================================================


@pytest.fixture
def upload_request(
    project,
    pdf_content,
):

    return RFPDocumentUpload(
        project_id=project.id,
        file_name="Customer_RFP.pdf",
        content=pdf_content,
    )


# ==================================================
# Helper: retrieve stored PDF files
# ==================================================


def get_stored_files(tmp_path):

    return list(
        (tmp_path / "uploads" / "rfp").rglob("*.pdf")
    )


# ==================================================
# Test 1: Database registration failure
# ==================================================


def test_registration_failure_removes_file(
    document_service,
    upload_request,
    tmp_path,
    monkeypatch,
):

    original_add = RFPDocumentRepository.add

    def fail_after_insert(self, instance):

        original_add(self, instance)

        # The physical file and flushed database
        # record must exist at this point.
        assert len(get_stored_files(tmp_path)) == 1

        assert self.get_by_id(instance.id) is not None

        raise RuntimeError(
            "Simulated registration failure"
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            RFPDocumentRepository,
            "add",
            fail_after_insert,
        )

        with pytest.raises(
            RuntimeError,
            match="Simulated registration failure",
        ):

            document_service.upload_document(
                upload_request
            )

    assert get_stored_files(tmp_path) == []

    result = document_service.list_project_documents(
        upload_request.project_id
    )

    assert result.total == 0


# ==================================================
# Test 2: Actual PostgreSQL execution failure
# ==================================================


def test_database_error_removes_file(
    document_service,
    upload_request,
    tmp_path,
    monkeypatch,
):

    original_add = RFPDocumentRepository.add

    def fail_with_database_error(self, instance):

        original_add(self, instance)

        assert len(get_stored_files(tmp_path)) == 1

        self.session.execute(
            text("SELECT 1 / 0")
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            RFPDocumentRepository,
            "add",
            fail_with_database_error,
        )

        with pytest.raises(DatabaseOperationError):

            document_service.upload_document(
                upload_request
            )

    assert get_stored_files(tmp_path) == []

    result = document_service.list_project_documents(
        upload_request.project_id
    )

    assert result.total == 0


# ==================================================
# Test 3: Compensating cleanup failure
# ==================================================


def test_cleanup_failure_preserves_original_error(
    document_service,
    storage_service,
    upload_request,
    tmp_path,
    monkeypatch,
):

    def fail_registration(self, instance):

        raise RuntimeError(
            "Original registration failure"
        )

    def fail_cleanup(*args, **kwargs):

        raise FileStorageError(
            "Simulated cleanup failure"
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            RFPDocumentRepository,
            "add",
            fail_registration,
        )

        patch.setattr(
            storage_service,
            "delete_file",
            fail_cleanup,
        )

        with pytest.raises(
            RuntimeError,
            match="Original registration failure",
        ):

            document_service.upload_document(
                upload_request
            )

    # The cleanup failed, so the physical file remains.
    assert len(get_stored_files(tmp_path)) == 1

    result = document_service.list_project_documents(
        upload_request.project_id
    )

    assert result.total == 0


# ==================================================
# Test 4: Uncertain transaction completion
# ==================================================


def test_uncertain_commit_preserves_file(
    document_service,
    upload_request,
    tmp_path,
    monkeypatch,
):

    original_transaction = (
        document_service.transaction_manager.transaction
    )

    @contextmanager
    def uncertain_transaction():

        with original_transaction() as session:

            yield session

        # Simulate an error after transaction completion.
        raise DatabaseOperationError(
            "Simulated uncertain commit outcome"
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            document_service.transaction_manager,
            "transaction",
            uncertain_transaction,
        )

        with pytest.raises(
            DatabaseOperationError,
            match="Simulated uncertain commit outcome",
        ):

            document_service.upload_document(
                upload_request
            )

    files = get_stored_files(tmp_path)

    assert len(files) == 1

    result = document_service.list_project_documents(
        upload_request.project_id
    )

    assert result.total == 1

    document = result.items[0]

    assert files[0].stem == str(document.id)

    assert files[0].read_bytes() == upload_request.content
