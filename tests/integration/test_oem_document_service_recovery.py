
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import fitz
import pytest

from sqlalchemy.exc import IntegrityError

from backend.core.exceptions import (
    DatabaseOperationError,
    DuplicateResourceError,
    FileStorageError,
    FileValidationError,
    ValidationError,
)

from backend.models.oem_product import OEMProduct

from backend.repositories.oem_document_repository import (
    OEMDocumentRepository,
)

from backend.schemas.oem_document import (
    OEMDocumentUpload,
)

from backend.services.file_storage_service import (
    FileStorageService,
)

from backend.services.oem_document_service import (
    OEMDocumentService,
)


pytestmark = pytest.mark.integration


# =========================================================
# FIXTURES
# =========================================================


@pytest.fixture
def storage_root(tmp_path):

    return tmp_path / "uploads"


@pytest.fixture
def storage_service(storage_root):

    return FileStorageService(storage_root)


@pytest.fixture
def service(
    test_session_factory,
    storage_service,
):

    return OEMDocumentService(
        session_factory=test_session_factory,
        file_storage_service=storage_service,
    )


@pytest.fixture
def product_id(test_session_factory):

    with test_session_factory() as session:

        with session.begin():

            product = OEMProduct(
                manufacturer="Recovery Test Manufacturer",
                model_name=f"Model-{uuid4().hex}",
                category="Storage",
                is_active=True,
            )

            session.add(product)
            session.flush()

            product_id = product.id

    return product_id


@pytest.fixture
def pdf_content():

    with fitz.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            "Enterprise storage specifications",
        )

        return document.tobytes()


@pytest.fixture
def upload_request(
    product_id,
    pdf_content,
):

    return OEMDocumentUpload(
        product_id=product_id,
        file_name="datasheet.pdf",
        content=pdf_content,
    )


@pytest.fixture
def uploaded_document(
    service,
    upload_request,
):

    return service.upload_document(
        upload_request
    )


def make_database_error(
    sqlstate="23505",
    table_name="oem_documents",
    constraint_name=(
        "uq_oem_documents_product_file_hash"
    ),
):

    original = Exception(
        "Simulated database failure"
    )

    original.sqlstate = sqlstate

    original.diag = SimpleNamespace(
        table_name=table_name,
        constraint_name=constraint_name,
    )

    return IntegrityError(
        "INSERT INTO oem_documents",
        {},
        original,
    )


# =========================================================
# SERVICE REQUEST VALIDATION
# =========================================================


class TestServiceRequestValidation:

    @pytest.mark.parametrize(
        "data",
        [None, {}, [], "invalid", 123],
    )
    def test_invalid_upload_request(
        self,
        service,
        data,
    ):

        with pytest.raises(ValidationError):

            service.upload_document(data)

    @pytest.mark.parametrize(
        "data",
        [None, {}, [], "invalid", 123],
    )
    def test_invalid_update_request(
        self,
        service,
        data,
    ):

        with pytest.raises(ValidationError):

            service.update_document(
                uuid4(),
                data,
            )

    @pytest.mark.parametrize(
        "method_name",
        [
            "get_document",
            "list_product_documents",
            "activate_document",
            "deactivate_document",
            "download_document",
            "verify_document_integrity",
        ],
    )
    @pytest.mark.parametrize(
        "invalid_id",
        [None, "", "invalid-uuid", 123, True],
    )
    def test_invalid_uuid(
        self,
        service,
        method_name,
        invalid_id,
    ):

        method = getattr(
            service,
            method_name,
        )

        with pytest.raises(ValidationError):

            method(invalid_id)

    @pytest.mark.parametrize(
        "offset",
        [-1, True, 1.5, "0", None],
    )
    def test_invalid_offset(
        self,
        service,
        product_id,
        offset,
    ):

        with pytest.raises(ValidationError):

            service.list_product_documents(
                product_id,
                offset=offset,
            )

    @pytest.mark.parametrize(
        "limit",
        [0, -1, 1001, True, 1.5, "10", None],
    )
    def test_invalid_limit(
        self,
        service,
        product_id,
        limit,
    ):

        with pytest.raises(ValidationError):

            service.list_product_documents(
                product_id,
                limit=limit,
            )

    @pytest.mark.parametrize(
        "value",
        [None, 0, 1, "true", "false", []],
    )
    def test_invalid_active_only(
        self,
        service,
        product_id,
        value,
    ):

        with pytest.raises(ValidationError):

            service.list_product_documents(
                product_id,
                active_only=value,
            )

    @pytest.mark.parametrize(
        "value",
        [None, 0, 1, "true", "false"],
    )
    def test_invalid_lifecycle_boolean(
        self,
        service,
        value,
    ):

        with pytest.raises(ValidationError):

            service._change_document_active_status(
                uuid4(),
                value,
            )


# =========================================================
# FILTER VALIDATION
# =========================================================


class TestFilterValidation:

    @pytest.mark.parametrize(
        "value",
        [
            None,
            "",
            " ",
            123,
            [],
            "unsupported_type",
            "a" * 51,
        ],
    )
    def test_invalid_document_type(
        self,
        service,
        product_id,
        value,
    ):

        with pytest.raises(ValidationError):

            service.get_documents_by_type(
                product_id,
                value,
            )

    @pytest.mark.parametrize(
        "value",
        [
            None,
            "",
            "invalid",
            "PROCESSED",
            123,
            [],
        ],
    )
    def test_invalid_document_status(
        self,
        service,
        product_id,
        value,
    ):

        with pytest.raises(ValidationError):

            service.get_documents_by_status(
                product_id,
                value,
            )

    @pytest.mark.parametrize(
        "value",
        [None, "", " ", 123, [], "a" * 101],
    )
    def test_invalid_document_version(
        self,
        service,
        product_id,
        value,
    ):

        with pytest.raises(ValidationError):

            service.get_documents_by_version(
                product_id,
                value,
            )

    @pytest.mark.parametrize(
        "value",
        [None, "", " ", 123, [], "a" * 256],
    )
    def test_invalid_search(
        self,
        service,
        product_id,
        value,
    ):

        with pytest.raises(ValidationError):

            service.search_documents(
                product_id,
                value,
            )

    @pytest.mark.parametrize(
        "filters",
        [
            {"document_type": "invalid"},
            {"status": "invalid"},
            {"document_version": ""},
            {"search": " "},
        ],
    )
    def test_invalid_combined_filters(
        self,
        service,
        product_id,
        filters,
    ):

        with pytest.raises(ValidationError):

            service.list_product_documents(
                product_id,
                **filters,
            )

    def test_maximum_version_length(
        self,
        service,
        product_id,
    ):

        result = service.get_documents_by_version(
            product_id,
            "a" * 100,
        )

        assert result.total == 0

    def test_maximum_search_length(
        self,
        service,
        product_id,
    ):

        result = service.search_documents(
            product_id,
            "a" * 255,
        )

        assert result.total == 0


# =========================================================
# FILE VALIDATION FAILURES
# =========================================================


class TestFileValidationFailures:

    @pytest.mark.parametrize(
        "file_name,content",
        [
            ("specification.exe", b"invalid"),
            ("datasheet.pdf", b"not a valid PDF"),
            ("datasheet.docx", b"invalid Word file"),
            ("datasheet.xlsx", b"invalid Excel file"),
        ],
    )
    def test_invalid_file_rejected(
        self,
        service,
        product_id,
        storage_root,
        file_name,
        content,
    ):

        request = OEMDocumentUpload(
            product_id=product_id,
            file_name=file_name,
            content=content,
        )

        with pytest.raises(FileValidationError):

            service.upload_document(request)

        assert service.get_document_summary(
            product_id
        ).total_documents == 0

        assert not any(
            path.is_file()
            for path in storage_root.rglob("*")
        )


# =========================================================
# TRANSACTION AND STORAGE RECOVERY
# =========================================================


class TestUploadRecovery:

    def test_storage_failure(
        self,
        service,
        storage_service,
        upload_request,
        product_id,
        monkeypatch,
    ):

        def fail_storage(*args, **kwargs):

            raise FileStorageError(
                "Simulated storage failure"
            )

        monkeypatch.setattr(
            storage_service,
            "save_file",
            fail_storage,
        )

        with pytest.raises(FileStorageError):

            service.upload_document(
                upload_request
            )

        assert service.get_document_summary(
            product_id
        ).total_documents == 0

    def test_database_insert_failure_cleans_file(
        self,
        service,
        upload_request,
        product_id,
        storage_root,
        monkeypatch,
    ):

        def fail_insert(*args, **kwargs):

            raise make_database_error(
                constraint_name="unrelated_constraint"
            )

        monkeypatch.setattr(
            OEMDocumentRepository,
            "add",
            fail_insert,
        )

        with pytest.raises(DatabaseOperationError):

            service.upload_document(
                upload_request
            )

        assert service.get_document_summary(
            product_id
        ).total_documents == 0

        assert not list(
            storage_root.rglob("*.pdf")
        )

    def test_refresh_failure_rolls_back_insert(
        self,
        service,
        upload_request,
        product_id,
        storage_root,
        monkeypatch,
    ):

        def fail_refresh(*args, **kwargs):

            raise make_database_error(
                constraint_name="unrelated_constraint"
            )

        monkeypatch.setattr(
            OEMDocumentRepository,
            "refresh",
            fail_refresh,
        )

        with pytest.raises(DatabaseOperationError):

            service.upload_document(
                upload_request
            )

        assert service.get_document_summary(
            product_id
        ).total_documents == 0

        assert not list(
            storage_root.rglob("*.pdf")
        )

    def test_duplicate_constraint_translation(
        self,
        service,
        upload_request,
        product_id,
        storage_root,
        monkeypatch,
    ):

        def fail_insert(*args, **kwargs):

            raise make_database_error()

        monkeypatch.setattr(
            OEMDocumentRepository,
            "add",
            fail_insert,
        )

        with pytest.raises(DuplicateResourceError):

            service.upload_document(
                upload_request
            )

        assert service.get_document_summary(
            product_id
        ).total_documents == 0

        assert not list(
            storage_root.rglob("*.pdf")
        )

    def test_cleanup_failure_preserves_original_error(
        self,
        service,
        storage_service,
        upload_request,
        product_id,
        storage_root,
        monkeypatch,
    ):

        def fail_insert(*args, **kwargs):

            raise make_database_error(
                constraint_name="unrelated_constraint"
            )

        def fail_cleanup(*args, **kwargs):

            raise FileStorageError(
                "Simulated cleanup failure"
            )

        monkeypatch.setattr(
            OEMDocumentRepository,
            "add",
            fail_insert,
        )

        monkeypatch.setattr(
            storage_service,
            "delete_file",
            fail_cleanup,
        )

        with pytest.raises(DatabaseOperationError):

            service.upload_document(
                upload_request
            )

        assert service.get_document_summary(
            product_id
        ).total_documents == 0

        # Cleanup failed, so the orphaned file remains
        # available for future reconciliation.
        assert len(list(
            storage_root.rglob("*.pdf")
        )) == 1

    def test_uncertain_commit_preserves_file(
        self,
        service,
        upload_request,
        product_id,
        storage_root,
        monkeypatch,
    ):

        original_transaction = (
            service.transaction_manager.transaction
        )

        @contextmanager
        def uncertain_transaction():

            with original_transaction() as session:

                yield session

            # Simulate losing confirmation after the
            # transaction has successfully exited.
            raise DatabaseOperationError(
                "Simulated uncertain commit outcome"
            )

        with monkeypatch.context() as patch:

            patch.setattr(
                service.transaction_manager,
                "transaction",
                uncertain_transaction,
            )

            with pytest.raises(DatabaseOperationError):

                service.upload_document(
                    upload_request
                )

        assert len(list(
            storage_root.rglob("*.pdf")
        )) == 1

        assert service.get_document_summary(
            product_id
        ).total_documents == 1

    def test_cleanup_preserves_existing_documents(
        self,
        service,
        uploaded_document,
        product_id,
        storage_root,
        monkeypatch,
    ):

        existing_files = set(
            storage_root.rglob("*.pdf")
        )

        with fitz.open() as document:

            page = document.new_page()

            page.insert_text(
                (72, 72),
                "Different technical specification",
            )

            content = document.tobytes()

        request = OEMDocumentUpload(
            product_id=product_id,
            file_name="second.pdf",
            content=content,
        )

        def fail_insert(*args, **kwargs):

            raise make_database_error(
                constraint_name="unrelated_constraint"
            )

        monkeypatch.setattr(
            OEMDocumentRepository,
            "add",
            fail_insert,
        )

        with pytest.raises(DatabaseOperationError):

            service.upload_document(request)

        assert set(
            storage_root.rglob("*.pdf")
        ) == existing_files

        assert service.get_document_summary(
            product_id
        ).total_documents == 1

        assert service.verify_document_integrity(
            uploaded_document.id
        ).is_valid is True


# =========================================================
# DATABASE EXCEPTION IDENTIFICATION
# =========================================================


class TestDatabaseExceptionIdentification:

    def test_non_database_error(self):

        assert not (
            OEMDocumentService
            ._is_duplicate_document_error(
                ValueError("Invalid value")
            )
        )

    def test_database_error_without_integrity_cause(self):

        error = DatabaseOperationError(
            "Database failure"
        )

        assert not (
            OEMDocumentService
            ._is_duplicate_document_error(error)
        )

    @pytest.mark.parametrize(
        "sqlstate,table_name,constraint_name,expected",
        [
            (
                "23505",
                "oem_documents",
                "uq_oem_documents_product_file_hash",
                True,
            ),
            (
                "23503",
                "oem_documents",
                "uq_oem_documents_product_file_hash",
                False,
            ),
            (
                "23505",
                "rfp_documents",
                "uq_oem_documents_product_file_hash",
                False,
            ),
            (
                "23505",
                "oem_documents",
                "another_unique_constraint",
                False,
            ),
            (
                None,
                None,
                None,
                False,
            ),
        ],
    )
    def test_constraint_identification(
        self,
        sqlstate,
        table_name,
        constraint_name,
        expected,
    ):

        original = make_database_error(
            sqlstate=sqlstate,
            table_name=table_name,
            constraint_name=constraint_name,
        )

        error = DatabaseOperationError(
            "Database failure"
        )

        error.__cause__ = original

        result = (
            OEMDocumentService
            ._is_duplicate_document_error(error)
        )

        assert result is expected


# =========================================================
# DOWNLOAD AND INTEGRITY EXCEPTIONS
# =========================================================


class TestStorageExceptions:

    def test_download_storage_error_propagates(
        self,
        service,
        storage_service,
        uploaded_document,
        monkeypatch,
    ):

        def fail_read(*args, **kwargs):

            raise FileStorageError(
                "Simulated file read failure"
            )

        monkeypatch.setattr(
            storage_service,
            "read_file",
            fail_read,
        )

        with pytest.raises(FileStorageError):

            service.download_document(
                uploaded_document.id
            )

    def test_integrity_size_error_propagates(
        self,
        service,
        storage_service,
        uploaded_document,
        monkeypatch,
    ):

        def fail_size(*args, **kwargs):

            raise FileStorageError(
                "Simulated file size failure"
            )

        monkeypatch.setattr(
            storage_service,
            "get_file_size",
            fail_size,
        )

        with pytest.raises(FileStorageError):

            service.verify_document_integrity(
                uploaded_document.id
            )

    def test_integrity_hash_error_propagates(
        self,
        service,
        storage_service,
        uploaded_document,
        monkeypatch,
    ):

        def fail_hash(*args, **kwargs):

            raise FileStorageError(
                "Simulated hash verification failure"
            )

        monkeypatch.setattr(
            storage_service,
            "verify_integrity",
            fail_hash,
        )

        with pytest.raises(FileStorageError):

            service.verify_document_integrity(
                uploaded_document.id
            )

    def test_unsupported_download_mime_type(
        self,
        service,
        uploaded_document,
        monkeypatch,
    ):

        monkeypatch.setattr(
            service,
            "MIME_TYPES",
            {},
        )

        with pytest.raises(FileStorageError):

            service.download_document(
                uploaded_document.id
            )


# =========================================================
# DEFAULT DEPENDENCY INITIALIZATION
# =========================================================


def test_default_service_initialization():

    service = OEMDocumentService()

    assert service.transaction_manager is not None

    assert service.file_validation_service is not None

    assert service.file_storage_service is not None
