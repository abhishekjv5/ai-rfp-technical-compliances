
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from backend.models import (
    OEMProduct,
    OEMDocument,
    DocumentChunk,
)

from backend.repositories import (
    OEMProductRepository,
    OEMDocumentRepository,
    DocumentChunkRepository,
)


pytestmark = pytest.mark.integration

EMBEDDING_DIMENSIONS = 1536
TEST_EMBEDDING_MODEL = "synthetic-test-model-v1"


# --------------------------------------------------
# Fixtures and helper functions
# --------------------------------------------------


@pytest.fixture
def product_repository(db_session):

    return OEMProductRepository(db_session)


@pytest.fixture
def document_repository(db_session):

    return OEMDocumentRepository(db_session)


@pytest.fixture
def chunk_repository(db_session):

    return DocumentChunkRepository(db_session)


@pytest.fixture
def sample_product(product_repository):

    return product_repository.add(
        OEMProduct(
            manufacturer="Test Storage Manufacturer",
            model_name=f"Storage-{uuid4().hex[:12]}",
            category="Enterprise Storage",
        )
    )


def create_oem_document(
    product_id,
    is_active=True,
):

    return OEMDocument(
        product_id=product_id,
        file_name="technical_datasheet.pdf",
        file_path="uploads/oem/technical_datasheet.pdf",
        file_type="pdf",
        file_size=204800,
        file_hash=hashlib.sha256(
            uuid4().bytes
        ).hexdigest(),
        document_type="datasheet",
        is_active=is_active,
    )


@pytest.fixture
def sample_document(
    document_repository,
    sample_product,
):

    document = document_repository.add(
        create_oem_document(sample_product.id)
    )

    return document_repository.update_status(
        document.id,
        "processed",
    )


def create_chunk(
    document_id,
    chunk_index=0,
    chunk_text="Supports 600 TB usable storage capacity.",
):

    return DocumentChunk(
        oem_document_id=document_id,
        chunk_index=chunk_index,
        chunk_text=chunk_text,
        token_count=len(chunk_text.split()),
        page_number=12,
        section_reference="Technical Specifications",
        source_reference={
            "page": 12,
            "section": "Technical Specifications",
        },
    )


def create_vector(first=1.0, second=0.0):

    vector = [0.0] * EMBEDDING_DIMENSIONS

    vector[0] = first
    vector[1] = second

    return vector


@pytest.fixture
def sample_chunk(
    chunk_repository,
    sample_document,
):

    return chunk_repository.add(
        create_chunk(sample_document.id)
    )


@pytest.fixture
def embedded_chunk(
    chunk_repository,
    sample_chunk,
):

    return chunk_repository.update_embedding(
        sample_chunk.id,
        create_vector(),
        TEST_EMBEDDING_MODEL,
    )


# --------------------------------------------------
# Chunk creation and retrieval
# --------------------------------------------------


def test_create_document_chunk(
    sample_chunk,
    sample_document,
):

    assert sample_chunk.id is not None

    assert (
        sample_chunk.oem_document_id
        == sample_document.id
    )

    assert sample_chunk.chunk_index == 0
    assert sample_chunk.token_count > 0
    assert sample_chunk.page_number == 12
    assert sample_chunk.created_at is not None


def test_default_embedding_values(sample_chunk):

    assert sample_chunk.embedding is None
    assert sample_chunk.embedding_model is None
    assert sample_chunk.embedded_at is None


def test_get_chunk_by_id(
    chunk_repository,
    sample_chunk,
):

    chunk = chunk_repository.get_by_id(
        sample_chunk.id
    )

    assert chunk is not None
    assert chunk.id == sample_chunk.id


def test_get_nonexistent_chunk(chunk_repository):

    assert chunk_repository.get_by_id(
        uuid4()
    ) is None


def test_add_multiple_chunks(
    chunk_repository,
    sample_document,
):

    chunks = [
        create_chunk(
            sample_document.id,
            chunk_index=index,
        )
        for index in range(3)
    ]

    saved = chunk_repository.add_many(chunks)

    assert len(saved) == 3

    assert all(
        chunk.id is not None
        for chunk in saved
    )


def test_add_empty_chunk_list(chunk_repository):

    assert chunk_repository.add_many([]) == []


def test_duplicate_chunk_index_rejected(
    db_session,
    chunk_repository,
    sample_chunk,
):

    duplicate = create_chunk(
        sample_chunk.oem_document_id,
        chunk_index=sample_chunk.chunk_index,
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            chunk_repository.add(duplicate)


def test_get_chunks_by_document(
    chunk_repository,
    sample_document,
    sample_chunk,
):

    chunks = chunk_repository.get_by_document(
        sample_document.id
    )

    assert sample_chunk.id in {
        chunk.id for chunk in chunks
    }


def test_get_chunk_by_index(
    chunk_repository,
    sample_document,
    sample_chunk,
):

    chunk = chunk_repository.get_by_chunk_index(
        sample_document.id,
        0,
    )

    assert chunk is not None
    assert chunk.id == sample_chunk.id


def test_invalid_chunk_index(
    chunk_repository,
    sample_document,
):

    with pytest.raises(ValueError):

        chunk_repository.get_by_chunk_index(
            sample_document.id,
            -1,
        )


def test_count_chunks_by_document(
    chunk_repository,
    sample_document,
):

    chunk_repository.add_many([
        create_chunk(
            sample_document.id,
            chunk_index=index,
        )
        for index in range(3)
    ])

    assert chunk_repository.count_by_document(
        sample_document.id
    ) == 3


# --------------------------------------------------
# Embedding storage and validation
# --------------------------------------------------


def test_store_embedding(
    chunk_repository,
    embedded_chunk,
):

    chunk_repository.refresh(embedded_chunk)

    assert embedded_chunk.embedding is not None

    assert len(
        embedded_chunk.embedding
    ) == EMBEDDING_DIMENSIONS

    assert embedded_chunk.embedding[0] == pytest.approx(1.0)

    assert (
        embedded_chunk.embedding_model
        == TEST_EMBEDDING_MODEL
    )

    assert embedded_chunk.embedded_at is not None


def test_update_existing_embedding(
    chunk_repository,
    embedded_chunk,
):

    updated = chunk_repository.update_embedding(
        embedded_chunk.id,
        create_vector(0.0, 1.0),
        "synthetic-test-model-v2",
    )

    chunk_repository.refresh(updated)

    assert updated.embedding[0] == pytest.approx(0.0)
    assert updated.embedding[1] == pytest.approx(1.0)

    assert (
        updated.embedding_model
        == "synthetic-test-model-v2"
    )


@pytest.mark.parametrize(
    "invalid_embedding",
    [
        [1.0] * 100,
        [1.0] * 1537,
        [0.0] * 1536,
        [float("nan")] * 1536,
        [float("inf")] * 1536,
        [float("-inf")] * 1536,
    ],
)
def test_invalid_embedding_rejected(
    chunk_repository,
    sample_chunk,
    invalid_embedding,
):

    with pytest.raises(ValueError):

        chunk_repository.update_embedding(
            sample_chunk.id,
            invalid_embedding,
            TEST_EMBEDDING_MODEL,
        )


@pytest.mark.parametrize(
    "invalid_model",
    [
        "",
        "   ",
        "x" * 151,
    ],
)
def test_invalid_embedding_model(
    chunk_repository,
    sample_chunk,
    invalid_model,
):

    with pytest.raises(ValueError):

        chunk_repository.update_embedding(
            sample_chunk.id,
            create_vector(),
            invalid_model,
        )


def test_update_nonexistent_chunk(
    chunk_repository,
):

    result = chunk_repository.update_embedding(
        uuid4(),
        create_vector(),
        TEST_EMBEDDING_MODEL,
    )

    assert result is None


def test_get_unembedded_chunks(
    chunk_repository,
    sample_document,
    embedded_chunk,
):

    unembedded = chunk_repository.add(
        create_chunk(
            sample_document.id,
            chunk_index=1,
        )
    )

    chunks = chunk_repository.get_unembedded_chunks(
        sample_document.id
    )

    chunk_ids = {
        chunk.id for chunk in chunks
    }

    assert unembedded.id in chunk_ids
    assert embedded_chunk.id not in chunk_ids


def test_count_unembedded_chunks(
    chunk_repository,
    sample_document,
    embedded_chunk,
):

    chunk_repository.add_many([
        create_chunk(
            sample_document.id,
            chunk_index=index,
        )
        for index in range(1, 3)
    ])

    assert chunk_repository.count_unembedded_chunks(
        sample_document.id
    ) == 2


# --------------------------------------------------
# Semantic search
# --------------------------------------------------


def test_semantic_search_exact_match(
    chunk_repository,
    sample_product,
    embedded_chunk,
):

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
        limit=10,
    )

    assert len(results) == 1

    chunk, similarity = results[0]

    assert chunk.id == embedded_chunk.id
    assert similarity == pytest.approx(1.0)


def test_semantic_search_ranking(
    chunk_repository,
    sample_product,
    sample_document,
    embedded_chunk,
):

    similar_chunk = chunk_repository.add(
        create_chunk(
            sample_document.id,
            chunk_index=1,
            chunk_text="Storage expansion specifications.",
        )
    )

    unrelated_chunk = chunk_repository.add(
        create_chunk(
            sample_document.id,
            chunk_index=2,
            chunk_text="Network connectivity specifications.",
        )
    )

    chunk_repository.update_embedding(
        similar_chunk.id,
        create_vector(0.8, 0.6),
        TEST_EMBEDDING_MODEL,
    )

    chunk_repository.update_embedding(
        unrelated_chunk.id,
        create_vector(0.0, 1.0),
        TEST_EMBEDDING_MODEL,
    )

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
        limit=10,
    )

    assert len(results) == 3

    assert results[0][0].id == embedded_chunk.id
    assert results[1][0].id == similar_chunk.id
    assert results[2][0].id == unrelated_chunk.id

    assert results[0][1] == pytest.approx(1.0)
    assert results[1][1] == pytest.approx(0.8, abs=1e-6)
    assert results[2][1] == pytest.approx(0.0)


def test_semantic_search_minimum_similarity(
    chunk_repository,
    sample_product,
    sample_document,
    embedded_chunk,
):

    low_similarity_chunk = chunk_repository.add(
        create_chunk(
            sample_document.id,
            chunk_index=1,
        )
    )

    chunk_repository.update_embedding(
        low_similarity_chunk.id,
        create_vector(0.0, 1.0),
        TEST_EMBEDDING_MODEL,
    )

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
        min_similarity=0.7,
    )

    assert len(results) == 1
    assert results[0][0].id == embedded_chunk.id


def test_semantic_search_model_isolation(
    chunk_repository,
    sample_product,
    embedded_chunk,
):

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model="different-embedding-model",
    )

    assert results == []


def test_semantic_search_excludes_unembedded_chunks(
    chunk_repository,
    sample_product,
    sample_chunk,
):

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
    )

    assert results == []


def test_semantic_search_excludes_inactive_documents(
    chunk_repository,
    document_repository,
    sample_product,
    sample_document,
    embedded_chunk,
):

    document_repository.set_active_status(
        sample_document.id,
        False,
    )

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
    )

    assert results == []


def test_semantic_search_excludes_inactive_products(
    chunk_repository,
    product_repository,
    sample_product,
    embedded_chunk,
):

    product_repository.set_active_status(
        sample_product.id,
        False,
    )

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
    )

    assert results == []


def test_semantic_search_excludes_unprocessed_documents(
    chunk_repository,
    document_repository,
    sample_product,
    sample_document,
    embedded_chunk,
):

    document_repository.update_status(
        sample_document.id,
        "processing",
    )

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
    )

    assert results == []


def test_semantic_search_product_isolation(
    product_repository,
    document_repository,
    chunk_repository,
    sample_product,
    embedded_chunk,
):

    second_product = product_repository.add(
        OEMProduct(
            manufacturer="Independent Manufacturer",
            model_name=f"Storage-{uuid4().hex[:12]}",
            category="Enterprise Storage",
        )
    )

    second_document = document_repository.add(
        create_oem_document(second_product.id)
    )

    document_repository.update_status(
        second_document.id,
        "processed",
    )

    second_chunk = chunk_repository.add(
        create_chunk(second_document.id)
    )

    chunk_repository.update_embedding(
        second_chunk.id,
        create_vector(),
        TEST_EMBEDDING_MODEL,
    )

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
    )

    chunk_ids = {
        chunk.id for chunk, similarity in results
    }

    assert embedded_chunk.id in chunk_ids
    assert second_chunk.id not in chunk_ids


def test_semantic_search_limit(
    chunk_repository,
    sample_product,
    sample_document,
    embedded_chunk,
):

    second_chunk = chunk_repository.add(
        create_chunk(
            sample_document.id,
            chunk_index=1,
        )
    )

    chunk_repository.update_embedding(
        second_chunk.id,
        create_vector(0.8, 0.6),
        TEST_EMBEDDING_MODEL,
    )

    results = chunk_repository.semantic_search(
        product_id=sample_product.id,
        query_embedding=create_vector(),
        embedding_model=TEST_EMBEDDING_MODEL,
        limit=1,
    )

    assert len(results) == 1
    assert results[0][0].id == embedded_chunk.id


def test_semantic_search_invalid_query_vector(
    chunk_repository,
    sample_product,
):

    with pytest.raises(ValueError):

        chunk_repository.semantic_search(
            product_id=sample_product.id,
            query_embedding=[1.0, 2.0],
            embedding_model=TEST_EMBEDDING_MODEL,
        )


# --------------------------------------------------
# Keyword search
# --------------------------------------------------


def test_keyword_search(
    chunk_repository,
    sample_product,
    sample_chunk,
):

    chunks = chunk_repository.keyword_search(
        sample_product.id,
        "600 TB",
    )

    assert sample_chunk.id in {
        chunk.id for chunk in chunks
    }


def test_keyword_search_case_insensitive(
    chunk_repository,
    sample_product,
    sample_chunk,
):

    chunks = chunk_repository.keyword_search(
        sample_product.id,
        "STORAGE CAPACITY",
    )

    assert sample_chunk.id in {
        chunk.id for chunk in chunks
    }


def test_keyword_search_no_match(
    chunk_repository,
    sample_product,
    sample_chunk,
):

    chunks = chunk_repository.keyword_search(
        sample_product.id,
        "nonexistent-technical-feature",
    )

    assert chunks == []


def test_keyword_search_without_embedding(
    chunk_repository,
    sample_product,
    sample_chunk,
):

    assert sample_chunk.embedding is None

    chunks = chunk_repository.keyword_search(
        sample_product.id,
        "600 TB",
    )

    assert sample_chunk.id in {
        chunk.id for chunk in chunks
    }


def test_keyword_search_excludes_inactive_documents(
    chunk_repository,
    document_repository,
    sample_product,
    sample_document,
    sample_chunk,
):

    document_repository.set_active_status(
        sample_document.id,
        False,
    )

    chunks = chunk_repository.keyword_search(
        sample_product.id,
        "600 TB",
    )

    assert chunks == []


def test_empty_keyword_rejected(
    chunk_repository,
    sample_product,
):

    with pytest.raises(ValueError):

        chunk_repository.keyword_search(
            sample_product.id,
            "   ",
        )


# --------------------------------------------------
# Pagination
# --------------------------------------------------


def test_chunk_pagination(
    chunk_repository,
    sample_document,
):

    chunk_repository.add_many([
        create_chunk(
            sample_document.id,
            chunk_index=index,
        )
        for index in range(3)
    ])

    first_page = chunk_repository.get_by_document(
        sample_document.id,
        offset=0,
        limit=2,
    )

    second_page = chunk_repository.get_by_document(
        sample_document.id,
        offset=2,
        limit=2,
    )

    assert len(first_page) == 2
    assert len(second_page) == 1

    assert {
        chunk.id for chunk in first_page
    }.isdisjoint({
        chunk.id for chunk in second_page
    })


def test_invalid_pagination(
    chunk_repository,
    sample_document,
):

    with pytest.raises(ValueError):

        chunk_repository.get_by_document(
            sample_document.id,
            offset=-1,
            limit=10,
        )
