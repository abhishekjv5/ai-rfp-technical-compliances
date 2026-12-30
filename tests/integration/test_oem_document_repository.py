
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import OEMProduct, OEMDocument
from backend.repositories import (
    OEMProductRepository,
    OEMDocumentRepository,
)


pytestmark = pytest.mark.integration


@pytest.fixture
def product_repository(
    db_session: Session,
) -> OEMProductRepository:

    return OEMProductRepository(db_session)


@pytest.fixture
def document_repository(
    db_session: Session,
) -> OEMDocumentRepository:

    return OEMDocumentRepository(db_session)


@pytest.fixture
def sample_product(product_repository):

    return product_repository.add(
        OEMProduct(
            manufacturer="Test Enterprise Storage",
            model_name=f"Storage-{uuid4().hex[:12]}",
            category="Enterprise Storage",
        )
    )


def create_oem_document(
    product_id,
    file_name="technical_datasheet.pdf",
    file_hash=None,
    document_type="datasheet",
    document_version="1.0",
    status="uploaded",
    is_active=True,
):

    if file_hash is None:
        file_hash = hashlib.sha256(
            uuid4().bytes
        ).hexdigest()

    return OEMDocument(
        product_id=product_id,
        file_name=file_name,
        file_path=f"uploads/oem/{file_name}",
        file_type="pdf",
        file_size=204800,
        file_hash=file_hash,
        document_type=document_type,
        document_version=document_version,
        status=status,
        is_active=is_active,
    )


@pytest.fixture
def sample_document(
    document_repository,
    sample_product,
):

    return document_repository.add(
        create_oem_document(sample_product.id)
    )


def test_create_oem_document(
    sample_document,
    sample_product,
):

    assert sample_document.id is not None
    assert sample_document.product_id == sample_product.id
    assert sample_document.file_name == "technical_datasheet.pdf"
    assert sample_document.file_size == 204800
    assert len(sample_document.file_hash) == 64
    assert sample_document.uploaded_at is not None


def test_default_document_values(
    document_repository,
    sample_product,
):

    document = document_repository.add(
        OEMDocument(
            product_id=sample_product.id,
            file_name="default.pdf",
            file_path="uploads/oem/default.pdf",
            file_type="pdf",
            file_size=1024,
            file_hash=hashlib.sha256(
                uuid4().bytes
            ).hexdigest(),
        )
    )

    assert document.status == "uploaded"
    assert document.document_type == "datasheet"
    assert document.is_active is True
    assert document.processed_at is None
    assert document.error_message is None


def test_get_document_by_id(
    document_repository,
    sample_document,
):

    document = document_repository.get_by_id(
        sample_document.id
    )

    assert document is not None
    assert document.id == sample_document.id


def test_get_nonexistent_document(document_repository):

    assert document_repository.get_by_id(uuid4()) is None


def test_get_documents_by_product(
    document_repository,
    sample_product,
    sample_document,
):

    documents = document_repository.get_by_product(
        sample_product.id
    )

    assert sample_document.id in {
        document.id for document in documents
    }

    assert all(
        document.product_id == sample_product.id
        for document in documents
    )


def test_get_document_by_file_hash(
    document_repository,
    sample_product,
    sample_document,
):

    document = document_repository.get_by_file_hash(
        sample_product.id,
        sample_document.file_hash,
    )

    assert document is not None
    assert document.id == sample_document.id


def test_duplicate_document_rejected(
    db_session,
    document_repository,
    sample_document,
):

    duplicate = create_oem_document(
        product_id=sample_document.product_id,
        file_name="renamed_datasheet.pdf",
        file_hash=sample_document.file_hash,
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            document_repository.add(duplicate)

    original = document_repository.get_by_id(
        sample_document.id
    )

    assert original is not None


def test_same_file_allowed_for_different_products(
    product_repository,
    document_repository,
    sample_document,
):

    second_product = product_repository.add(
        OEMProduct(
            manufacturer="Second Manufacturer",
            model_name=f"Model-{uuid4().hex[:12]}",
            category="Enterprise Storage",
        )
    )

    second_document = document_repository.add(
        create_oem_document(
            product_id=second_product.id,
            file_hash=sample_document.file_hash,
        )
    )

    assert second_document.id != sample_document.id
    assert second_document.file_hash == sample_document.file_hash
    assert second_document.product_id != sample_document.product_id


def test_get_documents_by_type(
    document_repository,
    sample_product,
    sample_document,
):

    manual = document_repository.add(
        create_oem_document(
            product_id=sample_product.id,
            file_name="installation_manual.pdf",
            document_type="manual",
        )
    )

    documents = document_repository.get_by_document_type(
        sample_product.id,
        "DATASHEET",
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert manual.id not in document_ids


def test_get_documents_by_version(
    document_repository,
    sample_product,
    sample_document,
):

    newer_document = document_repository.add(
        create_oem_document(
            product_id=sample_product.id,
            document_version="2.0",
        )
    )

    documents = document_repository.get_by_version(
        sample_product.id,
        "1.0",
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert newer_document.id not in document_ids


def test_get_documents_by_status(
    document_repository,
    sample_product,
    sample_document,
):

    processed_document = document_repository.add(
        create_oem_document(sample_product.id)
    )

    document_repository.update_status(
        processed_document.id,
        "processed",
    )

    documents = document_repository.get_by_status(
        sample_product.id,
        "uploaded",
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert processed_document.id not in document_ids


def test_exclude_inactive_documents(
    document_repository,
    sample_product,
    sample_document,
):

    inactive_document = document_repository.add(
        create_oem_document(
            product_id=sample_product.id,
            is_active=False,
        )
    )

    documents = document_repository.get_by_product(
        sample_product.id
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert inactive_document.id not in document_ids


def test_include_inactive_documents(
    document_repository,
    sample_product,
    sample_document,
):

    inactive_document = document_repository.add(
        create_oem_document(
            product_id=sample_product.id,
            is_active=False,
        )
    )

    documents = document_repository.get_by_product(
        sample_product.id,
        active_only=False,
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert inactive_document.id in document_ids


def test_inactive_document_hash_lookup(
    document_repository,
    sample_document,
):

    document_repository.set_active_status(
        sample_document.id,
        False,
    )

    document = document_repository.get_by_file_hash(
        sample_document.product_id,
        sample_document.file_hash,
    )

    assert document is not None
    assert document.id == sample_document.id
    assert document.is_active is False


def test_update_document_to_processing(
    document_repository,
    sample_document,
):

    document = document_repository.update_status(
        sample_document.id,
        "processing",
    )

    assert document.status == "processing"
    assert document.processed_at is None


def test_update_document_to_processed(
    document_repository,
    sample_document,
):

    document_repository.update_status(
        sample_document.id,
        "processing",
    )

    document = document_repository.update_status(
        sample_document.id,
        "processed",
    )

    assert document.status == "processed"
    assert document.processed_at is not None
    assert document.error_message is None


def test_update_document_to_failed(
    document_repository,
    sample_document,
):

    document = document_repository.update_status(
        sample_document.id,
        "failed",
        error_message="Unable to parse OEM datasheet",
    )

    assert document.status == "failed"
    assert document.error_message == (
        "Unable to parse OEM datasheet"
    )
    assert document.processed_at is None


def test_failed_status_requires_error_message(
    document_repository,
    sample_document,
):

    with pytest.raises(ValueError):
        document_repository.update_status(
            sample_document.id,
            "failed",
        )


def test_nonfailed_status_rejects_error_message(
    document_repository,
    sample_document,
):

    with pytest.raises(ValueError):
        document_repository.update_status(
            sample_document.id,
            "processed",
            error_message="Unexpected error",
        )


def test_invalid_document_status(
    document_repository,
    sample_document,
):

    with pytest.raises(ValueError):
        document_repository.update_status(
            sample_document.id,
            "invalid_status",
        )


def test_update_nonexistent_document(document_repository):

    assert document_repository.update_status(
        uuid4(),
        "processing",
    ) is None


def test_deactivate_document(
    document_repository,
    sample_document,
):

    document = document_repository.set_active_status(
        sample_document.id,
        False,
    )

    assert document is not None
    assert document.is_active is False


def test_reactivate_document(
    document_repository,
    sample_document,
):

    document_repository.set_active_status(
        sample_document.id,
        False,
    )

    document = document_repository.set_active_status(
        sample_document.id,
        True,
    )

    assert document is not None
    assert document.is_active is True


def test_set_active_nonexistent_document(
    document_repository,
):

    assert document_repository.set_active_status(
        uuid4(),
        False,
    ) is None


def test_count_documents_by_product(
    document_repository,
    sample_product,
    sample_document,
):

    document_repository.add(
        create_oem_document(
            product_id=sample_product.id,
            is_active=False,
        )
    )

    assert document_repository.count_by_product(
        sample_product.id
    ) == 1

    assert document_repository.count_by_product(
        sample_product.id,
        active_only=False,
    ) == 2


def test_get_pending_documents(
    document_repository,
    sample_product,
    sample_document,
):

    inactive_document = document_repository.add(
        create_oem_document(
            product_id=sample_product.id,
            is_active=False,
        )
    )

    documents = document_repository.get_pending_documents(
        limit=100
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert inactive_document.id not in document_ids

    assert all(
        document.status == "uploaded"
        for document in documents
    )


def test_pending_documents_exclude_inactive_products(
    product_repository,
    document_repository,
    sample_product,
    sample_document,
):

    product_repository.set_active_status(
        sample_product.id,
        False,
    )

    documents = document_repository.get_pending_documents(
        limit=100
    )

    assert sample_document.id not in {
        document.id for document in documents
    }


def test_get_processed_documents(
    document_repository,
    sample_product,
    sample_document,
):

    document_repository.update_status(
        sample_document.id,
        "processed",
    )

    uploaded_document = document_repository.add(
        create_oem_document(sample_product.id)
    )

    documents = document_repository.get_processed_documents(
        sample_product.id
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert uploaded_document.id not in document_ids


def test_processed_documents_exclude_inactive_documents(
    document_repository,
    sample_product,
    sample_document,
):

    document_repository.update_status(
        sample_document.id,
        "processed",
    )

    document_repository.set_active_status(
        sample_document.id,
        False,
    )

    documents = document_repository.get_processed_documents(
        sample_product.id
    )

    assert sample_document.id not in {
        document.id for document in documents
    }


def test_processed_documents_exclude_inactive_products(
    product_repository,
    document_repository,
    sample_product,
    sample_document,
):

    document_repository.update_status(
        sample_document.id,
        "processed",
    )

    product_repository.set_active_status(
        sample_product.id,
        False,
    )

    documents = document_repository.get_processed_documents(
        sample_product.id
    )

    assert sample_document.id not in {
        document.id for document in documents
    }


def test_product_document_isolation(
    product_repository,
    document_repository,
    sample_product,
    sample_document,
):

    second_product = product_repository.add(
        OEMProduct(
            manufacturer="Independent Manufacturer",
            model_name=f"Model-{uuid4().hex[:12]}",
            category="Enterprise Storage",
        )
    )

    second_document = document_repository.add(
        create_oem_document(second_product.id)
    )

    documents = document_repository.get_by_product(
        sample_product.id
    )

    document_ids = {
        document.id for document in documents
    }

    assert sample_document.id in document_ids
    assert second_document.id not in document_ids


def test_document_pagination(
    document_repository,
    sample_product,
):

    for index in range(3):

        document_repository.add(
            create_oem_document(
                product_id=sample_product.id,
                file_name=f"datasheet_{index}.pdf",
            )
        )

    first_page = document_repository.get_by_product(
        sample_product.id,
        offset=0,
        limit=2,
    )

    second_page = document_repository.get_by_product(
        sample_product.id,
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


def test_invalid_pagination(
    document_repository,
    sample_product,
):

    with pytest.raises(ValueError):
        document_repository.get_by_product(
            sample_product.id,
            offset=-1,
            limit=10,
        )
