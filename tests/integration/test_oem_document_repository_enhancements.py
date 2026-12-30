
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

import pytest

from backend.models.oem_document import OEMDocument
from backend.models.oem_product import OEMProduct
from backend.repositories.oem_document_repository import (
    OEMDocumentRepository,
)


pytestmark = pytest.mark.integration


# =========================================================
# FIXTURES
# =========================================================


@pytest.fixture
def repository(db_session):

    return OEMDocumentRepository(db_session)


@pytest.fixture
def sample_product(db_session):

    product = OEMProduct(
        manufacturer="Dell Technologies",
        model_name=f"PowerStore-{uuid4().hex}",
        category="Storage",
        is_active=True,
    )

    db_session.add(product)
    db_session.flush()

    return product


@pytest.fixture
def another_product(db_session):

    product = OEMProduct(
        manufacturer="HPE",
        model_name=f"Alletra-{uuid4().hex}",
        category="Storage",
        is_active=True,
    )

    db_session.add(product)
    db_session.flush()

    return product


@pytest.fixture
def create_document(repository):

    def factory(
        product_id,
        file_name="datasheet.pdf",
        document_type="datasheet",
        document_version="1.0",
        status="uploaded",
        is_active=True,
        file_size=1048576,
        uploaded_at=None,
    ):

        document_id = uuid4()

        document = OEMDocument(
            id=document_id,
            product_id=product_id,
            file_name=file_name,
            file_path=(
                f"oem/{product_id}/{document_id}.pdf"
            ),
            file_type="pdf",
            file_size=file_size,
            file_hash=sha256(
                document_id.bytes
            ).hexdigest(),
            document_type=document_type,
            document_version=document_version,
            status=status,
            is_active=is_active,
            uploaded_at=(
                uploaded_at
                or datetime.now(timezone.utc)
            ),
            processed_at=(
                datetime.now(timezone.utc)
                if status == "processed"
                else None
            ),
            error_message=(
                "Document processing failed."
                if status == "failed"
                else None
            ),
        )

        repository.add(document)

        return document

    return factory


@pytest.fixture
def document_inventory(
    sample_product,
    create_document,
):

    product_id = sample_product.id

    return {
        "datasheet_v1": create_document(
            product_id,
            file_name="PowerStore_Datasheet_V1.pdf",
            document_version="1.0",
            status="processed",
        ),

        "datasheet_v2": create_document(
            product_id,
            file_name="PowerStore_Datasheet_V2.pdf",
            document_version="2.0",
            status="processed",
        ),

        "manual": create_document(
            product_id,
            file_name="PowerStore_Manual.pdf",
            document_type="manual",
            document_version="2.0",
            status="uploaded",
        ),

        "inactive": create_document(
            product_id,
            file_name="PowerStore_Old.pdf",
            document_version="1.0",
            status="processed",
            is_active=False,
        ),

        "failed": create_document(
            product_id,
            file_name="PowerStore_Failed.pdf",
            document_type="technical_guide",
            status="failed",
        ),

        "processing": create_document(
            product_id,
            file_name="PowerStore_Processing.pdf",
            document_type="technical_guide",
            status="processing",
        ),
    }


# =========================================================
# COMBINED FILTERING
# =========================================================


class TestCombinedFiltering:

    def test_all_active_documents(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.list_documents(
            sample_product.id
        )

        assert len(documents) == 5
        assert all(doc.is_active for doc in documents)

    def test_include_inactive_documents(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.list_documents(
            sample_product.id,
            active_only=False,
        )

        assert len(documents) == 6

    def test_combined_filters(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.list_documents(
            sample_product.id,
            document_type=" DATASHEET ",
            document_version=" 2.0 ",
            status="processed",
            search="powerstore",
        )

        assert len(documents) == 1

        assert documents[0].id == (
            document_inventory["datasheet_v2"].id
        )

    def test_combined_filters_include_inactive(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.list_documents(
            sample_product.id,
            document_type="datasheet",
            document_version="1.0",
            status="processed",
            active_only=False,
        )

        assert len(documents) == 2

    def test_no_matching_documents(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.list_documents(
            sample_product.id,
            document_type="manual",
            status="failed",
        )

        assert documents == []

    def test_unknown_product(
        self,
        repository,
    ):

        assert repository.list_documents(
            uuid4()
        ) == []

    def test_product_isolation(
        self,
        repository,
        sample_product,
        another_product,
        document_inventory,
        create_document,
    ):

        other_document = create_document(
            another_product.id,
            file_name="PowerStore_Datasheet.pdf",
        )

        documents = repository.list_documents(
            sample_product.id,
            search="powerstore",
            active_only=False,
        )

        assert len(documents) == 6

        assert other_document.id not in {
            doc.id for doc in documents
        }


# =========================================================
# DOCUMENT SEARCH
# =========================================================


class TestDocumentSearch:

    def test_case_insensitive_filename_search(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.search_documents(
            sample_product.id,
            "POWERSTORE",
        )

        assert len(documents) == 5

    def test_search_by_document_type(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.search_documents(
            sample_product.id,
            "technical_guide",
        )

        assert len(documents) == 2

    def test_search_by_version(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.search_documents(
            sample_product.id,
            "2.0",
        )

        assert len(documents) == 2

    def test_search_normalization(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.search_documents(
            sample_product.id,
            "  POWERSTORE  ",
        )

        assert len(documents) == 5

    def test_search_includes_inactive_when_requested(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.search_documents(
            sample_product.id,
            "powerstore",
            active_only=False,
        )

        assert len(documents) == 6

    def test_no_search_results(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert repository.search_documents(
            sample_product.id,
            "nonexistent-document",
        ) == []

    @pytest.mark.parametrize(
        "character",
        ["%", "_", "/"],
    )
    def test_literal_search_characters(
        self,
        repository,
        sample_product,
        create_document,
        character,
    ):

        expected = create_document(
            sample_product.id,
            file_name=f"storage{character}guide.pdf",
        )

        create_document(
            sample_product.id,
            file_name="storageXguide.pdf",
        )

        documents = repository.search_documents(
            sample_product.id,
            character,
        )

        assert len(documents) == 1
        assert documents[0].id == expected.id

        assert repository.count_search_results(
            sample_product.id,
            character,
        ) == 1


# =========================================================
# FILTERED COUNTS
# =========================================================


class TestDocumentCounts:

    def test_active_count(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert repository.count_documents(
            sample_product.id
        ) == 5

    def test_total_count(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert repository.count_documents(
            sample_product.id,
            active_only=False,
        ) == 6

    def test_count_by_document_type(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert repository.count_by_document_type(
            sample_product.id,
            " DATASHEET ",
        ) == 2

        assert repository.count_by_document_type(
            sample_product.id,
            "datasheet",
            active_only=False,
        ) == 3

    @pytest.mark.parametrize(
        "status,expected",
        [
            ("uploaded", 1),
            ("processing", 1),
            ("processed", 2),
            ("failed", 1),
        ],
    )
    def test_count_by_status(
        self,
        repository,
        sample_product,
        document_inventory,
        status,
        expected,
    ):

        assert repository.count_by_status(
            sample_product.id,
            status,
        ) == expected

    def test_count_by_version(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert repository.count_by_version(
            sample_product.id,
            "1.0",
        ) == 4

        assert repository.count_by_version(
            sample_product.id,
            "1.0",
            active_only=True,
        ) == 3

    def test_count_search_results(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert repository.count_search_results(
            sample_product.id,
            "powerstore",
        ) == 5

    def test_combined_filter_count(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert repository.count_documents(
            sample_product.id,
            document_type="datasheet",
            document_version="1.0",
            status="processed",
            search="powerstore",
            active_only=False,
        ) == 2

    @pytest.mark.parametrize(
        "filters",
        [
            {},
            {"active_only": False},
            {"document_type": "datasheet"},
            {"status": "processed"},
            {"document_version": "2.0"},
            {"search": "PowerStore"},
            {
                "document_type": "datasheet",
                "status": "processed",
                "active_only": False,
            },
        ],
    )
    def test_list_and_count_consistency(
        self,
        repository,
        sample_product,
        document_inventory,
        filters,
    ):

        documents = repository.list_documents(
            sample_product.id,
            **filters,
        )

        count = repository.count_documents(
            sample_product.id,
            **filters,
        )

        assert count == len(documents)

    def test_empty_count(self, repository):

        assert repository.count_documents(
            uuid4()
        ) == 0


# =========================================================
# PAGINATION AND ORDERING
# =========================================================


class TestDocumentPagination:

    def test_paginated_results(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        first_page = repository.list_documents(
            sample_product.id,
            offset=0,
            limit=2,
        )

        second_page = repository.list_documents(
            sample_product.id,
            offset=2,
            limit=2,
        )

        assert len(first_page) == 2
        assert len(second_page) == 2

        assert {
            doc.id for doc in first_page
        }.isdisjoint({
            doc.id for doc in second_page
        })

        assert repository.count_documents(
            sample_product.id
        ) == 5

    def test_offset_beyond_available_records(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert repository.list_documents(
            sample_product.id,
            offset=100,
        ) == []

    def test_newest_document_first(
        self,
        repository,
        sample_product,
        create_document,
    ):

        now = datetime.now(timezone.utc)

        older = create_document(
            sample_product.id,
            uploaded_at=now - timedelta(days=1),
        )

        newer = create_document(
            sample_product.id,
            uploaded_at=now,
        )

        documents = repository.list_documents(
            sample_product.id
        )

        assert [doc.id for doc in documents] == [
            newer.id,
            older.id,
        ]

    def test_deterministic_order_for_equal_timestamps(
        self,
        repository,
        sample_product,
        create_document,
    ):

        now = datetime.now(timezone.utc)

        created = [
            create_document(
                sample_product.id,
                uploaded_at=now,
            )
            for _ in range(3)
        ]

        documents = repository.list_documents(
            sample_product.id
        )

        assert [doc.id for doc in documents] == sorted(
            doc.id for doc in created
        )

    def test_maximum_page_size(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        assert len(repository.list_documents(
            sample_product.id,
            limit=1000,
        )) == 5


# =========================================================
# DOCUMENT SUMMARY
# =========================================================


class TestDocumentSummary:

    def test_product_summary(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        summary = repository.get_document_summary(
            sample_product.id
        )

        assert summary == {
            "total_documents": 6,
            "active_documents": 5,
            "inactive_documents": 1,
            "uploaded_documents": 1,
            "processing_documents": 1,
            "processed_documents": 3,
            "failed_documents": 1,
            "total_file_size": 6 * 1048576,
        }

    def test_empty_product_summary(
        self,
        repository,
        sample_product,
    ):

        summary = repository.get_document_summary(
            sample_product.id
        )

        assert len(summary) == 8
        assert all(value == 0 for value in summary.values())

    def test_unknown_product_summary(
        self,
        repository,
    ):

        summary = repository.get_document_summary(
            uuid4()
        )

        assert all(value == 0 for value in summary.values())

    def test_global_summary(
        self,
        repository,
        sample_product,
        another_product,
        document_inventory,
        create_document,
    ):

        before = repository.get_document_summary()

        create_document(
            another_product.id,
            file_size=2097152,
        )

        after = repository.get_document_summary()

        assert after["total_documents"] == (
            before["total_documents"] + 1
        )

        assert after["total_file_size"] == (
            before["total_file_size"] + 2097152
        )

    def test_summary_product_isolation(
        self,
        repository,
        sample_product,
        another_product,
        document_inventory,
        create_document,
    ):

        create_document(
            another_product.id,
            file_size=2097152,
        )

        summary = repository.get_document_summary(
            sample_product.id
        )

        assert summary["total_documents"] == 6

    def test_summary_count_consistency(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        summary = repository.get_document_summary(
            sample_product.id
        )

        assert summary["total_documents"] == (
            summary["active_documents"]
            + summary["inactive_documents"]
        )

        assert summary["total_documents"] == (
            summary["uploaded_documents"]
            + summary["processing_documents"]
            + summary["processed_documents"]
            + summary["failed_documents"]
        )

    def test_summary_includes_inactive_products(
        self,
        repository,
        db_session,
        sample_product,
        document_inventory,
    ):

        sample_product.is_active = False

        db_session.flush()

        summary = repository.get_document_summary(
            sample_product.id
        )

        assert summary["total_documents"] == 6


# =========================================================
# ROW-LEVEL LOCKING
# =========================================================


class TestDocumentLocking:

    def test_get_for_update(
        self,
        repository,
        sample_product,
        create_document,
    ):

        document = create_document(sample_product.id)

        locked_document = repository.get_for_update(
            document.id
        )

        assert locked_document is not None
        assert locked_document.id == document.id

    def test_lock_missing_document(
        self,
        repository,
    ):

        assert repository.get_for_update(
            uuid4()
        ) is None

    def test_lock_inactive_document(
        self,
        repository,
        sample_product,
        create_document,
    ):

        document = create_document(
            sample_product.id,
            is_active=False,
        )

        locked_document = repository.get_for_update(
            document.id
        )

        assert locked_document is not None
        assert locked_document.is_active is False


# =========================================================
# LIFECYCLE AND TIMESTAMPS
# =========================================================


class TestDocumentLifecycle:

    def test_idempotent_activation(
        self,
        repository,
        sample_product,
        create_document,
    ):

        document = create_document(
            sample_product.id,
            is_active=True,
        )

        original_timestamp = document.updated_at

        result = repository.set_active_status(
            document.id,
            True,
        )

        repository.refresh(result)

        assert result.is_active is True
        assert result.updated_at == original_timestamp

    def test_idempotent_deactivation(
        self,
        repository,
        sample_product,
        create_document,
    ):

        document = create_document(
            sample_product.id,
            is_active=False,
        )

        original_timestamp = document.updated_at

        result = repository.set_active_status(
            document.id,
            False,
        )

        repository.refresh(result)

        assert result.is_active is False
        assert result.updated_at == original_timestamp

    def test_deactivation_preserves_metadata(
        self,
        repository,
        sample_product,
        create_document,
    ):

        document = create_document(
            sample_product.id,
            status="processed",
        )

        original_hash = document.file_hash
        original_path = document.file_path
        original_status = document.status
        original_processed_at = document.processed_at

        result = repository.set_active_status(
            document.id,
            False,
        )

        assert result.is_active is False
        assert result.file_hash == original_hash
        assert result.file_path == original_path
        assert result.status == original_status

        assert result.processed_at == (
            original_processed_at
        )

    def test_updated_at_changes_on_metadata_update(
        self,
        repository,
        db_session,
        sample_product,
        create_document,
    ):

        document = create_document(sample_product.id)

        historical_timestamp = (
            datetime.now(timezone.utc)
            - timedelta(days=1)
        )

        document.updated_at = historical_timestamp

        db_session.flush()

        document.document_version = "3.0"

        db_session.flush()
        repository.refresh(document)

        assert document.updated_at > historical_timestamp

    def test_updated_at_changes_on_deactivation(
        self,
        repository,
        db_session,
        sample_product,
        create_document,
    ):

        document = create_document(sample_product.id)

        historical_timestamp = (
            datetime.now(timezone.utc)
            - timedelta(days=1)
        )

        document.updated_at = historical_timestamp

        db_session.flush()

        result = repository.set_active_status(
            document.id,
            False,
        )

        repository.refresh(result)

        assert result.updated_at > historical_timestamp

    def test_version_filter_backward_compatibility(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.get_by_version(
            sample_product.id,
            "1.0",
        )

        assert len(documents) == 4

        assert any(
            not doc.is_active for doc in documents
        )

    def test_version_filter_active_only(
        self,
        repository,
        sample_product,
        document_inventory,
    ):

        documents = repository.get_by_version(
            sample_product.id,
            "1.0",
            active_only=True,
        )

        assert len(documents) == 3

        assert all(
            doc.is_active for doc in documents
        )


# =========================================================
# INPUT VALIDATION
# =========================================================


class TestRepositoryValidation:

    @pytest.mark.parametrize(
        "offset",
        [-1, True, 1.5, "0", None],
    )
    def test_invalid_offset(
        self,
        repository,
        sample_product,
        offset,
    ):

        with pytest.raises(ValueError):

            repository.list_documents(
                sample_product.id,
                offset=offset,
            )

    @pytest.mark.parametrize(
        "limit",
        [0, -1, 1001, True, 1.5, "10", None],
    )
    def test_invalid_limit(
        self,
        repository,
        sample_product,
        limit,
    ):

        with pytest.raises(ValueError):

            repository.list_documents(
                sample_product.id,
                limit=limit,
            )

    @pytest.mark.parametrize(
        "value",
        [None, 0, 1, "true", "false", []],
    )
    def test_invalid_active_only(
        self,
        repository,
        sample_product,
        value,
    ):

        with pytest.raises(ValueError):

            repository.list_documents(
                sample_product.id,
                active_only=value,
            )

        with pytest.raises(ValueError):

            repository.count_documents(
                sample_product.id,
                active_only=value,
            )

    @pytest.mark.parametrize(
        "status",
        ["invalid", "", "PROCESSED", 1, []],
    )
    def test_invalid_status(
        self,
        repository,
        sample_product,
        status,
    ):

        with pytest.raises(ValueError):

            repository.list_documents(
                sample_product.id,
                status=status,
            )

    @pytest.mark.parametrize(
        "field,value",
        [
            ("document_type", ""),
            ("document_type", " "),
            ("document_type", 123),
            ("document_type", "a" * 51),
            ("document_version", ""),
            ("document_version", " "),
            ("document_version", 123),
            ("document_version", "a" * 101),
            ("search", ""),
            ("search", " "),
            ("search", 123),
            ("search", "a" * 256),
        ],
    )
    def test_invalid_filters(
        self,
        repository,
        sample_product,
        field,
        value,
    ):

        with pytest.raises(ValueError):

            repository.list_documents(
                sample_product.id,
                **{field: value},
            )

        with pytest.raises(ValueError):

            repository.count_documents(
                sample_product.id,
                **{field: value},
            )

    @pytest.mark.parametrize(
        "value",
        [None, 0, 1, "true", "false"],
    )
    def test_invalid_lifecycle_status(
        self,
        repository,
        value,
    ):

        with pytest.raises(ValueError):

            repository.set_active_status(
                uuid4(),
                value,
            )

    @pytest.mark.parametrize(
        "error_message",
        [None, "", " ", 123, []],
    )
    def test_failed_status_requires_valid_error(
        self,
        repository,
        error_message,
    ):

        with pytest.raises(ValueError):

            repository.update_status(
                uuid4(),
                "failed",
                error_message=error_message,
            )

    def test_nonfailed_status_rejects_error(
        self,
        repository,
    ):

        with pytest.raises(ValueError):

            repository.update_status(
                uuid4(),
                "processed",
                error_message="Unexpected error",
            )
