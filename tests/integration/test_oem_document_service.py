
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import fitz
import pytest

from docx import Document
from openpyxl import Workbook

from backend.core.exceptions import (
    DuplicateResourceError,
    FileStorageError,
    InvalidStateError,
    ResourceNotFoundError,
)

from backend.models.oem_product import OEMProduct

from backend.repositories.oem_document_repository import (
    OEMDocumentRepository,
)

from backend.schemas.oem_document import (
    OEMDocumentUpload,
    OEMDocumentUpdate,
    OEMDocumentStatus,
    OEMDocumentResponse,
)

from backend.services.file_storage_service import (
    FileStorageService,
)

from backend.services.oem_document_service import (
    OEMDocumentService,
)


pytestmark = pytest.mark.integration


# =========================================================
# DOCUMENT GENERATION HELPERS
# =========================================================


def make_pdf(text="Enterprise storage specifications"):

    with fitz.open() as document:

        page = document.new_page()

        page.insert_text(
            (72, 72),
            text,
        )

        return document.tobytes()


def make_docx():

    document = Document()

    document.add_heading(
        "Technical Specifications",
        level=1,
    )

    document.add_paragraph(
        "Storage capacity: 100 TB"
    )

    buffer = BytesIO()

    document.save(buffer)

    return buffer.getvalue()


def make_xlsx():

    workbook = Workbook()

    worksheet = workbook.active

    worksheet.title = "Specifications"

    worksheet.append([
        "Parameter",
        "Specification",
    ])

    worksheet.append([
        "Storage capacity",
        "100 TB",
    ])

    buffer = BytesIO()

    workbook.save(buffer)
    workbook.close()

    return buffer.getvalue()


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
def create_product(test_session_factory):

    def factory(is_active=True):

        with test_session_factory() as session:

            with session.begin():

                product = OEMProduct(
                    manufacturer="Dell Technologies",
                    model_name=f"PowerStore-{uuid4().hex}",
                    category="Storage",
                    is_active=is_active,
                )

                session.add(product)
                session.flush()

                product_id = product.id

        return product_id

    return factory


@pytest.fixture
def product_id(create_product):

    return create_product()


@pytest.fixture
def upload(service):

    def factory(
        product_id,
        file_name="datasheet.pdf",
        content=None,
        document_type="datasheet",
        document_version="1.0",
        publication_date=None,
        source_url=None,
    ):

        if content is None:

            content = make_pdf()

        request = OEMDocumentUpload(
            product_id=product_id,
            file_name=file_name,
            content=content,
            document_type=document_type,
            document_version=document_version,
            publication_date=publication_date,
            source_url=source_url,
        )

        return service.upload_document(request)

    return factory


@pytest.fixture
def uploaded_document(
    upload,
    product_id,
):

    return upload(product_id)


@pytest.fixture
def get_database_document(
    test_session_factory,
):

    def factory(document_id):

        with test_session_factory() as session:

            repository = OEMDocumentRepository(
                session
            )

            document = repository.get_by_id(
                document_id
            )

            assert document is not None

            session.expunge(document)

            return document

    return factory


@pytest.fixture
def physical_path(
    storage_root,
    get_database_document,
):

    def factory(document_id):

        document = get_database_document(
            document_id
        )

        return storage_root / document.file_path

    return factory


@pytest.fixture
def set_processing_status(
    test_session_factory,
):

    def factory(document_id, status):

        with test_session_factory() as session:

            with session.begin():

                repository = OEMDocumentRepository(
                    session
                )

                repository.update_status(
                    document_id,
                    status,
                    error_message=(
                        "Test processing failure"
                        if status == "failed"
                        else None
                    ),
                )

    return factory


@pytest.fixture
def inventory(
    upload,
    product_id,
    service,
    set_processing_status,
):

    documents = {
        "datasheet_v1": upload(
            product_id,
            file_name="PowerStore_Datasheet_V1.pdf",
            content=make_pdf("Datasheet version one"),
            document_version="1.0",
        ),

        "datasheet_v2": upload(
            product_id,
            file_name="PowerStore_Datasheet_V2.pdf",
            content=make_pdf("Datasheet version two"),
            document_version="2.0",
        ),

        "manual": upload(
            product_id,
            file_name="PowerStore_Manual.pdf",
            content=make_pdf("Installation manual"),
            document_type="manual",
            document_version="2.0",
        ),

        "inactive": upload(
            product_id,
            file_name="PowerStore_Old.pdf",
            content=make_pdf("Old datasheet"),
            document_version="1.0",
        ),

        "failed": upload(
            product_id,
            file_name="PowerStore_Failed.pdf",
            content=make_pdf("Failed technical guide"),
            document_type="technical_guide",
        ),

        "processing": upload(
            product_id,
            file_name="PowerStore_Processing.pdf",
            content=make_pdf("Processing technical guide"),
            document_type="technical_guide",
        ),
    }

    for key in [
        "datasheet_v1",
        "datasheet_v2",
        "inactive",
    ]:

        set_processing_status(
            documents[key].id,
            "processed",
        )

    set_processing_status(
        documents["failed"].id,
        "failed",
    )

    set_processing_status(
        documents["processing"].id,
        "processing",
    )

    service.deactivate_document(
        documents["inactive"].id
    )

    return documents


# =========================================================
# UPLOAD TESTS
# =========================================================


class TestOEMDocumentUpload:

    @pytest.mark.parametrize(
        "extension,generator",
        [
            ("pdf", make_pdf),
            ("docx", make_docx),
            ("xlsx", make_xlsx),
        ],
    )
    def test_upload_supported_formats(
        self,
        upload,
        product_id,
        physical_path,
        extension,
        generator,
    ):

        content = generator()

        response = upload(
            product_id,
            file_name=f"specification.{extension}",
            content=content,
        )

        assert isinstance(
            response,
            OEMDocumentResponse,
        )

        assert response.product_id == product_id

        assert response.file_type == extension

        assert response.file_size == len(content)

        assert response.file_hash == (
            sha256(content).hexdigest()
        )

        assert response.is_active is True

        assert response.status == (
            OEMDocumentStatus.UPLOADED
        )

        assert response.processed_at is None
        assert response.error_message is None

        assert response.uploaded_at is not None
        assert response.updated_at is not None

        path = physical_path(response.id)

        assert path.is_file()
        assert path.read_bytes() == content

    def test_upload_with_metadata(
        self,
        upload,
        product_id,
    ):

        response = upload(
            product_id,
            document_type=" TECHNICAL_GUIDE ",
            document_version=" 2.1 ",
            publication_date=date(2026, 12, 1),
            source_url="https://example.com/guide",
        )

        assert response.document_type == (
            "technical_guide"
        )

        assert response.document_version == "2.1"

        assert response.publication_date == (
            date(2026, 12, 1)
        )

        assert response.source_url == (
            "https://example.com/guide"
        )

    def test_default_upload_metadata(
        self,
        service,
        product_id,
    ):

        response = service.upload_document(
            OEMDocumentUpload(
                product_id=product_id,
                file_name="datasheet.pdf",
                content=make_pdf(),
            )
        )

        assert response.document_type == "datasheet"
        assert response.document_version is None
        assert response.publication_date is None
        assert response.source_url is None

    def test_upload_missing_product(
        self,
        upload,
    ):

        with pytest.raises(ResourceNotFoundError):

            upload(uuid4())

    def test_upload_inactive_product(
        self,
        upload,
        create_product,
    ):

        inactive_product = create_product(
            is_active=False
        )

        with pytest.raises(InvalidStateError):

            upload(inactive_product)

    def test_duplicate_same_filename(
        self,
        upload,
        product_id,
    ):

        content = make_pdf()

        upload(
            product_id,
            content=content,
        )

        with pytest.raises(DuplicateResourceError):

            upload(
                product_id,
                content=content,
            )

    def test_duplicate_different_filename(
        self,
        upload,
        product_id,
    ):

        content = make_pdf()

        upload(
            product_id,
            file_name="original.pdf",
            content=content,
        )

        with pytest.raises(DuplicateResourceError):

            upload(
                product_id,
                file_name="renamed.pdf",
                content=content,
            )

    def test_duplicate_inactive_document(
        self,
        upload,
        service,
        product_id,
    ):

        content = make_pdf()

        original = upload(
            product_id,
            content=content,
        )

        service.deactivate_document(original.id)

        with pytest.raises(DuplicateResourceError):

            upload(
                product_id,
                content=content,
            )

    def test_same_content_different_products(
        self,
        upload,
        create_product,
        product_id,
    ):

        other_product = create_product()

        content = make_pdf()

        first = upload(
            product_id,
            content=content,
        )

        second = upload(
            other_product,
            content=content,
        )

        assert first.id != second.id

        assert first.file_hash == second.file_hash

        assert first.product_id != second.product_id

    def test_same_filename_different_content(
        self,
        upload,
        product_id,
    ):

        first = upload(
            product_id,
            content=make_pdf("Version one"),
        )

        second = upload(
            product_id,
            content=make_pdf("Version two"),
        )

        assert first.id != second.id

        assert first.file_name == second.file_name

        assert first.file_hash != second.file_hash

    def test_duplicate_does_not_create_extra_file(
        self,
        upload,
        product_id,
        storage_root,
    ):

        content = make_pdf()

        upload(
            product_id,
            content=content,
        )

        before = set(
            storage_root.rglob("*.pdf")
        )

        with pytest.raises(DuplicateResourceError):

            upload(
                product_id,
                content=content,
            )

        after = set(
            storage_root.rglob("*.pdf")
        )

        assert before == after

    def test_response_excludes_storage_path(
        self,
        uploaded_document,
    ):

        response_data = (
            uploaded_document.model_dump()
        )

        assert "file_path" not in response_data
        assert "content" not in response_data


# =========================================================
# RETRIEVAL TESTS
# =========================================================


class TestOEMDocumentRetrieval:

    def test_get_document(
        self,
        service,
        uploaded_document,
    ):

        response = service.get_document(
            uploaded_document.id
        )

        assert response == uploaded_document

    def test_get_missing_document(
        self,
        service,
    ):

        with pytest.raises(ResourceNotFoundError):

            service.get_document(uuid4())

    def test_get_inactive_document(
        self,
        service,
        uploaded_document,
    ):

        service.deactivate_document(
            uploaded_document.id
        )

        response = service.get_document(
            uploaded_document.id
        )

        assert response.is_active is False

    def test_list_active_documents(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.list_product_documents(
            product_id
        )

        assert response.total == 5
        assert len(response.items) == 5

        assert all(
            item.is_active
            for item in response.items
        )

    def test_list_all_documents(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.list_product_documents(
            product_id,
            active_only=False,
        )

        assert response.total == 6
        assert len(response.items) == 6

    def test_empty_product_document_list(
        self,
        service,
        product_id,
    ):

        response = service.list_product_documents(
            product_id
        )

        assert response.total == 0
        assert response.items == []
        assert response.has_more is False

    def test_list_missing_product(
        self,
        service,
    ):

        with pytest.raises(ResourceNotFoundError):

            service.list_product_documents(
                uuid4()
            )

    def test_list_inactive_product(
        self,
        service,
        create_product,
    ):

        inactive_product = create_product(
            is_active=False
        )

        response = service.list_product_documents(
            inactive_product
        )

        assert response.total == 0

    def test_product_isolation(
        self,
        service,
        upload,
        create_product,
        product_id,
        inventory,
    ):

        other_product = create_product()

        other_document = upload(
            other_product
        )

        response = service.list_product_documents(
            product_id,
            active_only=False,
        )

        assert response.total == 6

        assert other_document.id not in {
            item.id for item in response.items
        }

    def test_paginated_documents(
        self,
        service,
        product_id,
        inventory,
    ):

        first = service.list_product_documents(
            product_id,
            offset=0,
            limit=2,
        )

        second = service.list_product_documents(
            product_id,
            offset=2,
            limit=2,
        )

        final = service.list_product_documents(
            product_id,
            offset=4,
            limit=2,
        )

        assert first.total == 5
        assert second.total == 5
        assert final.total == 5

        assert len(first.items) == 2
        assert len(second.items) == 2
        assert len(final.items) == 1

        assert first.has_more is True
        assert second.has_more is True
        assert final.has_more is False

        ids = [
            item.id
            for page in [first, second, final]
            for item in page.items
        ]

        assert len(set(ids)) == 5

    def test_offset_beyond_total(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.list_product_documents(
            product_id,
            offset=100,
        )

        assert response.total == 5
        assert response.items == []
        assert response.has_more is False


# =========================================================
# FILTERING AND SEARCH
# =========================================================


class TestOEMDocumentFiltering:

    def test_filter_by_type(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.get_documents_by_type(
            product_id,
            " DATASHEET ",
        )

        assert response.total == 2

        assert all(
            item.document_type == "datasheet"
            for item in response.items
        )

    def test_filter_type_include_inactive(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.get_documents_by_type(
            product_id,
            "datasheet",
            active_only=False,
        )

        assert response.total == 3

    @pytest.mark.parametrize(
        "status,expected",
        [
            ("uploaded", 1),
            ("processing", 1),
            ("processed", 2),
            ("failed", 1),
        ],
    )
    def test_filter_by_status(
        self,
        service,
        product_id,
        inventory,
        status,
        expected,
    ):

        response = service.get_documents_by_status(
            product_id,
            status,
        )

        assert response.total == expected

        assert all(
            item.status == status
            for item in response.items
        )

    def test_filter_by_version(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.get_documents_by_version(
            product_id,
            " 2.0 ",
        )

        assert response.total == 2

        assert all(
            item.document_version == "2.0"
            for item in response.items
        )

    def test_version_excludes_inactive_by_default(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.get_documents_by_version(
            product_id,
            "1.0",
        )

        assert response.total == 3

    def test_version_includes_inactive_when_requested(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.get_documents_by_version(
            product_id,
            "1.0",
            active_only=False,
        )

        assert response.total == 4

    def test_combined_filters(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.list_product_documents(
            product_id,
            document_type="datasheet",
            document_version="2.0",
            status="processed",
            search="powerstore",
        )

        assert response.total == 1

        assert response.items[0].id == (
            inventory["datasheet_v2"].id
        )

    def test_combined_filters_no_match(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.list_product_documents(
            product_id,
            document_type="manual",
            status="failed",
        )

        assert response.total == 0
        assert response.items == []

    def test_case_insensitive_search(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.search_documents(
            product_id,
            " POWERSTORE ",
        )

        assert response.total == 5

    def test_search_by_document_type(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.search_documents(
            product_id,
            "technical_guide",
        )

        assert response.total == 2

    def test_search_by_version(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.search_documents(
            product_id,
            "2.0",
        )

        assert response.total == 2

    def test_search_include_inactive(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.search_documents(
            product_id,
            "powerstore",
            active_only=False,
        )

        assert response.total == 6

    def test_search_no_match(
        self,
        service,
        product_id,
        inventory,
    ):

        response = service.search_documents(
            product_id,
            "nonexistent",
        )

        assert response.total == 0

    @pytest.mark.parametrize(
        "character",
        ["%", "_"],
    )
    def test_literal_search_characters(
        self,
        service,
        upload,
        product_id,
        character,
    ):

        expected = upload(
            product_id,
            file_name=f"storage{character}guide.pdf",
            content=make_pdf("Matching document"),
        )

        upload(
            product_id,
            file_name="storageXguide.pdf",
            content=make_pdf("Nonmatching document"),
        )

        response = service.search_documents(
            product_id,
            character,
        )

        assert response.total == 1
        assert response.items[0].id == expected.id


# =========================================================
# METADATA UPDATE TESTS
# =========================================================


class TestOEMDocumentUpdate:

    def test_update_document_type(
        self,
        service,
        uploaded_document,
    ):

        response = service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                document_type="manual"
            ),
        )

        assert response.document_type == "manual"

    def test_update_document_version(
        self,
        service,
        uploaded_document,
    ):

        response = service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                document_version="3.0"
            ),
        )

        assert response.document_version == "3.0"

    def test_update_publication_date(
        self,
        service,
        uploaded_document,
    ):

        response = service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                publication_date=date(2026, 12, 15)
            ),
        )

        assert response.publication_date == (
            date(2026, 12, 15)
        )

    def test_update_source_url(
        self,
        service,
        uploaded_document,
    ):

        response = service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                source_url="https://example.com/manual"
            ),
        )

        assert response.source_url == (
            "https://example.com/manual"
        )

    def test_update_multiple_fields(
        self,
        service,
        uploaded_document,
    ):

        response = service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                document_type="technical_guide",
                document_version="4.0",
                publication_date=date(2026, 12, 1),
                source_url="https://example.com/guide",
            ),
        )

        assert response.document_type == (
            "technical_guide"
        )

        assert response.document_version == "4.0"

        assert response.publication_date == (
            date(2026, 12, 1)
        )

        assert response.source_url == (
            "https://example.com/guide"
        )

    def test_clear_optional_metadata(
        self,
        service,
        upload,
        product_id,
    ):

        document = upload(
            product_id,
            document_version="2.0",
            publication_date=date(2026, 12, 1),
            source_url="https://example.com/datasheet",
        )

        response = service.update_document(
            document.id,
            OEMDocumentUpdate(
                document_version=None,
                publication_date=None,
                source_url=None,
            ),
        )

        assert response.document_version is None
        assert response.publication_date is None
        assert response.source_url is None

    def test_partial_update_preserves_other_fields(
        self,
        service,
        upload,
        product_id,
    ):

        original = upload(
            product_id,
            document_version="1.0",
            publication_date=date(2026, 12, 1),
            source_url="https://example.com/datasheet",
        )

        response = service.update_document(
            original.id,
            OEMDocumentUpdate(
                document_version="2.0"
            ),
        )

        assert response.document_version == "2.0"

        assert response.document_type == (
            original.document_type
        )

        assert response.publication_date == (
            original.publication_date
        )

        assert response.source_url == (
            original.source_url
        )

    def test_update_preserves_immutable_fields(
        self,
        service,
        uploaded_document,
        get_database_document,
    ):

        before = get_database_document(
            uploaded_document.id
        )

        response = service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                document_version="5.0"
            ),
        )

        after = get_database_document(
            uploaded_document.id
        )

        for field in [
            "id",
            "product_id",
            "file_name",
            "file_path",
            "file_type",
            "file_size",
            "file_hash",
            "uploaded_at",
            "status",
            "processed_at",
            "is_active",
        ]:

            assert getattr(before, field) == (
                getattr(after, field)
            )

        assert response.document_version == "5.0"

    def test_unchanged_metadata_is_idempotent(
        self,
        service,
        uploaded_document,
    ):

        response = service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                document_version=(
                    uploaded_document.document_version
                )
            ),
        )

        assert response.updated_at == (
            uploaded_document.updated_at
        )

    def test_update_missing_document(
        self,
        service,
    ):

        with pytest.raises(ResourceNotFoundError):

            service.update_document(
                uuid4(),
                OEMDocumentUpdate(
                    document_version="2.0"
                ),
            )

    def test_update_inactive_document(
        self,
        service,
        uploaded_document,
    ):

        service.deactivate_document(
            uploaded_document.id
        )

        response = service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                document_version="2.0"
            ),
        )

        assert response.is_active is False
        assert response.document_version == "2.0"

    def test_metadata_update_preserves_file(
        self,
        service,
        uploaded_document,
        physical_path,
    ):

        path = physical_path(
            uploaded_document.id
        )

        original_content = path.read_bytes()

        service.update_document(
            uploaded_document.id,
            OEMDocumentUpdate(
                document_type="manual"
            ),
        )

        assert path.read_bytes() == original_content


# =========================================================
# DOCUMENT LIFECYCLE
# =========================================================


class TestOEMDocumentLifecycle:

    def test_deactivate_document(
        self,
        service,
        uploaded_document,
    ):

        response = service.deactivate_document(
            uploaded_document.id
        )

        assert response.is_active is False

        stored = service.get_document(
            uploaded_document.id
        )

        assert stored.is_active is False

    def test_reactivate_document(
        self,
        service,
        uploaded_document,
    ):

        service.deactivate_document(
            uploaded_document.id
        )

        response = service.activate_document(
            uploaded_document.id
        )

        assert response.is_active is True

    def test_repeated_activation(
        self,
        service,
        uploaded_document,
    ):

        first = service.activate_document(
            uploaded_document.id
        )

        second = service.activate_document(
            uploaded_document.id
        )

        assert first.updated_at == second.updated_at

    def test_repeated_deactivation(
        self,
        service,
        uploaded_document,
    ):

        first = service.deactivate_document(
            uploaded_document.id
        )

        second = service.deactivate_document(
            uploaded_document.id
        )

        assert first.updated_at == second.updated_at

    @pytest.mark.parametrize(
        "method_name",
        [
            "activate_document",
            "deactivate_document",
        ],
    )
    def test_lifecycle_missing_document(
        self,
        service,
        method_name,
    ):

        method = getattr(
            service,
            method_name,
        )

        with pytest.raises(ResourceNotFoundError):

            method(uuid4())

    def test_deactivation_preserves_file(
        self,
        service,
        uploaded_document,
        physical_path,
    ):

        path = physical_path(
            uploaded_document.id
        )

        original_content = path.read_bytes()

        service.deactivate_document(
            uploaded_document.id
        )

        assert path.is_file()
        assert path.read_bytes() == original_content

    def test_deactivation_preserves_processing_status(
        self,
        service,
        uploaded_document,
        set_processing_status,
    ):

        set_processing_status(
            uploaded_document.id,
            "processed",
        )

        before = service.get_document(
            uploaded_document.id
        )

        after = service.deactivate_document(
            uploaded_document.id
        )

        assert after.status == before.status

        assert after.processed_at == (
            before.processed_at
        )

        assert after.file_hash == before.file_hash

    def test_lifecycle_changes_list_visibility(
        self,
        service,
        product_id,
        uploaded_document,
    ):

        service.deactivate_document(
            uploaded_document.id
        )

        active = service.list_product_documents(
            product_id
        )

        all_documents = (
            service.list_product_documents(
                product_id,
                active_only=False,
            )
        )

        assert active.total == 0
        assert all_documents.total == 1

        service.activate_document(
            uploaded_document.id
        )

        assert service.list_product_documents(
            product_id
        ).total == 1


# =========================================================
# DOCUMENT SUMMARY
# =========================================================


class TestOEMDocumentSummary:

    def test_product_summary(
        self,
        service,
        product_id,
        inventory,
    ):

        summary = service.get_document_summary(
            product_id
        )

        assert summary.total_documents == 6
        assert summary.active_documents == 5
        assert summary.inactive_documents == 1

        assert summary.uploaded_documents == 1
        assert summary.processing_documents == 1
        assert summary.processed_documents == 3
        assert summary.failed_documents == 1

        assert summary.total_file_size == sum(
            item.file_size
            for item in inventory.values()
        )

        assert (
            summary.processing_completion_percentage
            == 50.0
        )

    def test_empty_product_summary(
        self,
        service,
        product_id,
    ):

        summary = service.get_document_summary(
            product_id
        )

        assert summary.total_documents == 0
        assert summary.total_file_size == 0
        assert summary.total_size_mb == 0.0

        assert (
            summary.processing_completion_percentage
            == 0.0
        )

    def test_missing_product_summary(
        self,
        service,
    ):

        with pytest.raises(ResourceNotFoundError):

            service.get_document_summary(
                uuid4()
            )

    def test_global_summary(
        self,
        service,
        upload,
        create_product,
        inventory,
    ):

        before = service.get_document_summary()

        other_product = create_product()

        document = upload(other_product)

        after = service.get_document_summary()

        assert after.total_documents == (
            before.total_documents + 1
        )

        assert after.total_file_size == (
            before.total_file_size
            + document.file_size
        )

    def test_summary_after_deactivation(
        self,
        service,
        product_id,
        uploaded_document,
    ):

        service.deactivate_document(
            uploaded_document.id
        )

        summary = service.get_document_summary(
            product_id
        )

        assert summary.total_documents == 1
        assert summary.active_documents == 0
        assert summary.inactive_documents == 1

    def test_summary_product_isolation(
        self,
        service,
        upload,
        create_product,
        product_id,
        inventory,
    ):

        other_product = create_product()

        upload(other_product)

        summary = service.get_document_summary(
            product_id
        )

        assert summary.total_documents == 6


# =========================================================
# DOCUMENT DOWNLOAD
# =========================================================


class TestOEMDocumentDownload:

    @pytest.mark.parametrize(
        "extension,generator,mime_type",
        [
            ("txt", lambda: b"\xef\xbb\xbfStorage", "text/plain"),
            ("csv", lambda: b"name,value\r\nsize,42", "text/csv"),
            (
                "pdf",
                make_pdf,
                "application/pdf",
            ),
            (
                "docx",
                make_docx,
                "application/vnd.openxmlformats-"
                "officedocument.wordprocessingml.document",
            ),
            (
                "xlsx",
                make_xlsx,
                "application/vnd.openxmlformats-"
                "officedocument.spreadsheetml.sheet",
            ),
        ],
    )
    def test_download_supported_formats(
        self,
        service,
        upload,
        product_id,
        extension,
        generator,
        mime_type,
    ):

        content = generator()

        document = upload(
            product_id,
            file_name=f"specification.{extension}",
            content=content,
        )

        response = service.download_document(
            document.id
        )

        assert response.document_id == document.id

        assert response.file_name == (
            document.file_name
        )

        assert response.file_type == extension
        assert response.mime_type == mime_type
        assert response.file_size == len(content)
        assert response.content == content

    def test_download_inactive_document(
        self,
        service,
        uploaded_document,
    ):

        service.deactivate_document(
            uploaded_document.id
        )

        response = service.download_document(
            uploaded_document.id
        )

        assert response.document_id == (
            uploaded_document.id
        )

    def test_download_missing_document(
        self,
        service,
    ):

        with pytest.raises(ResourceNotFoundError):

            service.download_document(
                uuid4()
            )

    def test_download_missing_physical_file(
        self,
        service,
        uploaded_document,
        physical_path,
    ):

        physical_path(
            uploaded_document.id
        ).unlink()

        with pytest.raises(ResourceNotFoundError):

            service.download_document(
                uploaded_document.id
            )

    def test_download_size_mismatch(
        self,
        service,
        uploaded_document,
        physical_path,
    ):

        path = physical_path(
            uploaded_document.id
        )

        path.write_bytes(
            path.read_bytes() + b"modified"
        )

        with pytest.raises(FileStorageError):

            service.download_document(
                uploaded_document.id
            )

    def test_download_hash_mismatch(
        self,
        service,
        uploaded_document,
        physical_path,
    ):

        path = physical_path(
            uploaded_document.id
        )

        content = path.read_bytes()

        modified = bytes([
            content[0] ^ 1
        ]) + content[1:]

        assert len(modified) == len(content)

        path.write_bytes(modified)

        with pytest.raises(FileStorageError):

            service.download_document(
                uploaded_document.id
            )


# =========================================================
# PHYSICAL FILE INTEGRITY
# =========================================================


class TestOEMDocumentIntegrity:

    def test_valid_document_integrity(
        self,
        service,
        uploaded_document,
    ):

        result = service.verify_document_integrity(
            uploaded_document.id
        )

        assert result.file_exists is True
        assert result.size_matches is True
        assert result.hash_matches is True
        assert result.is_valid is True

    def test_missing_physical_file(
        self,
        service,
        uploaded_document,
        physical_path,
    ):

        physical_path(
            uploaded_document.id
        ).unlink()

        result = service.verify_document_integrity(
            uploaded_document.id
        )

        assert result.file_exists is False
        assert result.size_matches is False
        assert result.hash_matches is False
        assert result.is_valid is False

    def test_size_and_hash_mismatch(
        self,
        service,
        uploaded_document,
        physical_path,
    ):

        path = physical_path(
            uploaded_document.id
        )

        path.write_bytes(
            path.read_bytes() + b"modified"
        )

        result = service.verify_document_integrity(
            uploaded_document.id
        )

        assert result.file_exists is True
        assert result.size_matches is False
        assert result.hash_matches is False
        assert result.is_valid is False

    def test_same_size_hash_mismatch(
        self,
        service,
        uploaded_document,
        physical_path,
    ):

        path = physical_path(
            uploaded_document.id
        )

        content = path.read_bytes()

        modified = bytes([
            content[0] ^ 1
        ]) + content[1:]

        path.write_bytes(modified)

        result = service.verify_document_integrity(
            uploaded_document.id
        )

        assert result.file_exists is True
        assert result.size_matches is True
        assert result.hash_matches is False
        assert result.is_valid is False

    def test_integrity_missing_document(
        self,
        service,
    ):

        with pytest.raises(ResourceNotFoundError):

            service.verify_document_integrity(
                uuid4()
            )

    def test_integrity_inactive_document(
        self,
        service,
        uploaded_document,
    ):

        service.deactivate_document(
            uploaded_document.id
        )

        result = service.verify_document_integrity(
            uploaded_document.id
        )

        assert result.is_valid is True


def test_pptx_round_trip(service, upload, product_id, pptx_content):
    document = upload(product_id, file_name="sample.PPTX", content=pptx_content)
    result = service.download_document(document.id)
    assert result.content == pptx_content
    assert result.file_type == "pptx"
    assert result.mime_type == "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    assert result.file_size == len(pptx_content)
    assert document.file_hash == sha256(pptx_content).hexdigest()


def test_image_round_trip(service, upload, product_id, image_upload):
    extension, content, mime = image_upload
    document = upload(product_id, file_name=f"sample.{extension.upper()}", content=content)
    result = service.download_document(document.id)
    assert result.content == content
    assert result.file_type == extension
    assert result.mime_type == mime
    assert result.file_size == len(content)
    assert document.file_hash == sha256(content).hexdigest()
