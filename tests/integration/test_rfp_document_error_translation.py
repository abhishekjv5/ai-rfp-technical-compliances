
from pathlib import Path
from uuid import uuid4

import pymupdf
import pytest

from sqlalchemy import text

from backend.core.exceptions import (
    DatabaseOperationError,
    DuplicateResourceError,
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
# Generate genuine PDF content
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
# Temporary storage fixture
# ==================================================


@pytest.fixture
def storage_service(tmp_path):

    return FileStorageService(
        upload_dir=tmp_path / "uploads",
    )


# ==================================================
# Document service fixture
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
# Test project fixture
# ==================================================


@pytest.fixture
def project(test_session_factory):

    service = ProjectService(
        session_factory=test_session_factory,
    )

    return service.create_project(
        ProjectCreate(
            name="Database Error Translation Test",
            customer_name="Synthetic Test Customer",
            rfp_reference=f"ERROR-{uuid4().hex}",
        )
    )


# ==================================================
# Helper: retrieve physical PDF files
# ==================================================


def get_stored_files(tmp_path):

    return list(
        (tmp_path / "uploads" / "rfp").rglob("*.pdf")
    )


# ==================================================
# Test 1: Actual duplicate content constraint
# ==================================================


def test_database_duplicate_content_translation(
    document_service,
    project,
    tmp_path,
    monkeypatch,
):

    content = generate_pdf(
        "Enterprise storage requirements"
    )

    original_document = (
        document_service.upload_document(
            RFPDocumentUpload(
                project_id=project.id,
                file_name="Original_RFP.pdf",
                content=content,
            )
        )
    )

    assert len(get_stored_files(tmp_path)) == 1

    # Bypass application-level duplicate detection.
    # PostgreSQL must detect the duplicate instead.

    def bypass_duplicate_check(
        self,
        project_id,
        file_hash,
    ):

        return None

    with monkeypatch.context() as patch:

        patch.setattr(
            RFPDocumentRepository,
            "get_by_file_hash",
            bypass_duplicate_check,
        )

        with pytest.raises(
            DuplicateResourceError,
            match="identical RFP document",
        ) as captured_error:

            document_service.upload_document(
                RFPDocumentUpload(
                    project_id=project.id,
                    file_name="Duplicate_RFP.pdf",
                    content=content,
                )
            )

    assert isinstance(
        captured_error.value.__cause__,
        DatabaseOperationError,
    )

    result = document_service.list_project_documents(
        project.id
    )

    assert result.total == 1

    assert result.items[0].id == original_document.id

    files = get_stored_files(tmp_path)

    assert len(files) == 1

    assert files[0].stem == str(original_document.id)

    assert files[0].read_bytes() == content


# ==================================================
# Test 2: Unrelated unique constraint violation
# ==================================================


def test_primary_key_violation_not_translated(
    document_service,
    project,
    tmp_path,
    monkeypatch,
):

    original_content = generate_pdf(
        "Original storage specification"
    )

    original_document = (
        document_service.upload_document(
            RFPDocumentUpload(
                project_id=project.id,
                file_name="Original_RFP.pdf",
                content=original_content,
            )
        )
    )

    new_content = generate_pdf(
        "Different storage specification"
    )

    original_add = RFPDocumentRepository.add

    def force_primary_key_collision(
        self,
        instance,
    ):

        instance.id = original_document.id

        return original_add(
            self,
            instance,
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            RFPDocumentRepository,
            "add",
            force_primary_key_collision,
        )

        with pytest.raises(
            DatabaseOperationError
        ) as captured_error:

            document_service.upload_document(
                RFPDocumentUpload(
                    project_id=project.id,
                    file_name="Another_RFP.pdf",
                    content=new_content,
                )
            )

    assert not (
        document_service._is_duplicate_document_error(
            captured_error.value
        )
    )

    original_error = captured_error.value.__cause__

    assert original_error.orig.sqlstate == "23505"

    assert (
        original_error.orig.diag.constraint_name
        != document_service.DUPLICATE_FILE_CONSTRAINT
    )

    result = document_service.list_project_documents(
        project.id
    )

    assert result.total == 1

    files = get_stored_files(tmp_path)

    assert len(files) == 1

    assert files[0].stem == str(original_document.id)

    assert files[0].read_bytes() == original_content


# ==================================================
# Test 3: Unrelated database execution failure
# ==================================================


def test_unrelated_database_error_not_translated(
    document_service,
    project,
    tmp_path,
    monkeypatch,
):

    def fail_database_operation(
        self,
        instance,
    ):

        self.session.execute(
            text("SELECT 1 / 0")
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            RFPDocumentRepository,
            "add",
            fail_database_operation,
        )

        with pytest.raises(
            DatabaseOperationError
        ) as captured_error:

            document_service.upload_document(
                RFPDocumentUpload(
                    project_id=project.id,
                    file_name="Customer_RFP.pdf",
                    content=generate_pdf(
                        "Technical requirements"
                    ),
                )
            )

    assert not (
        document_service._is_duplicate_document_error(
            captured_error.value
        )
    )

    original_error = captured_error.value.__cause__

    assert original_error.orig.sqlstate == "22012"

    assert get_stored_files(tmp_path) == []

    result = document_service.list_project_documents(
        project.id
    )

    assert result.total == 0


# ==================================================
# Test 4: Non-database exception
# ==================================================


def test_non_database_error_not_translated():

    error = RuntimeError(
        "Unexpected application failure"
    )

    assert (
        RFPDocumentService._is_duplicate_document_error(
            error
        )
        is False
    )


# ==================================================
# Test 5: Database exception without original cause
# ==================================================


def test_database_error_without_cause_not_translated():

    error = DatabaseOperationError(
        "Database operation failed"
    )

    assert (
        RFPDocumentService._is_duplicate_document_error(
            error
        )
        is False
    )
