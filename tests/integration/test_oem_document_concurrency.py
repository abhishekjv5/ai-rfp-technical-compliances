
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock
from time import monotonic, sleep
from uuid import uuid4

import pymupdf
import pytest

from sqlalchemy import delete, select, text
from sqlalchemy.orm import sessionmaker

from backend.core.exceptions import (
    DuplicateResourceError,
    InvalidStateError,
)

from backend.models.oem_product import OEMProduct
from backend.models.oem_document import OEMDocument

from backend.repositories.oem_product_repository import (
    OEMProductRepository,
)

from backend.repositories.oem_document_repository import (
    OEMDocumentRepository,
)

from backend.schemas.oem_product import (
    OEMProductCreate,
)

from backend.schemas.oem_document import (
    OEMDocumentUpload,
    OEMDocumentUpdate,
)

from backend.services.oem_product_service import (
    OEMProductService,
)

from backend.services.oem_document_service import (
    OEMDocumentService,
)

from backend.services.file_storage_service import (
    FileStorageService,
)


pytestmark = [
    pytest.mark.integration,
    pytest.mark.concurrency,
]


WAIT_TIMEOUT = 10
BARRIER_TIMEOUT = 15
FUTURE_TIMEOUT = 60


# ==================================================
# Generate genuine PDF documents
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
# Independent committed database sessions
# ==================================================


@pytest.fixture
def concurrent_session_factory(test_engine):

    with test_engine.connect() as connection:

        database_name = connection.execute(
            text("SELECT current_database()")
        ).scalar_one()

        assert database_name == "rfpdb_test"

    return sessionmaker(
        bind=test_engine,
        autoflush=False,
        expire_on_commit=False,
    )


# ==================================================
# Isolated committed product catalogue
# ==================================================


@pytest.fixture
def catalogue(concurrent_session_factory):

    manufacturer = (
        f"DocumentConcurrency-{uuid4().hex}"
    )

    product_service = OEMProductService(
        session_factory=concurrent_session_factory,
    )

    def create_product():

        return product_service.create_product(
            OEMProductCreate(
                manufacturer=manufacturer,
                model_name=f"Storage-{uuid4().hex}",
                category="Storage",
            )
        )

    def get_documents():

        with concurrent_session_factory() as session:

            statement = (
                select(OEMDocument)
                .join(
                    OEMProduct,
                    OEMDocument.product_id
                    == OEMProduct.id,
                )
                .where(
                    OEMProduct.manufacturer
                    == manufacturer
                )
            )

            return list(
                session.scalars(statement).all()
            )

    try:

        yield (
            product_service,
            create_product,
            get_documents,
        )

    finally:

        with concurrent_session_factory.begin() as session:

            product_ids = select(
                OEMProduct.id
            ).where(
                OEMProduct.manufacturer
                == manufacturer
            )

            session.execute(
                delete(OEMDocument).where(
                    OEMDocument.product_id.in_(
                        product_ids
                    )
                )
            )

            session.execute(
                delete(OEMProduct).where(
                    OEMProduct.manufacturer
                    == manufacturer
                )
            )

        assert get_documents() == []

        with concurrent_session_factory() as session:

            remaining = session.scalars(
                select(OEMProduct.id).where(
                    OEMProduct.manufacturer
                    == manufacturer
                )
            ).all()

            assert remaining == []


# ==================================================
# Isolated physical storage
# ==================================================


@pytest.fixture
def upload_directory(tmp_path):

    return tmp_path / "uploads"


@pytest.fixture
def document_service_factory(
    concurrent_session_factory,
    upload_directory,
):

    def factory():

        storage_service = FileStorageService(
            upload_dir=upload_directory,
        )

        return OEMDocumentService(
            session_factory=concurrent_session_factory,
            file_storage_service=storage_service,
        )

    return factory


# ==================================================
# Upload request helper
# ==================================================


def make_request(
    product_id,
    content,
    file_name="datasheet.pdf",
):

    return OEMDocumentUpload(
        product_id=product_id,
        file_name=file_name,
        content=content,
        document_type="datasheet",
        document_version="1.0",
        source_url="https://example.com/original",
    )


# ==================================================
# Transaction timeout configuration
# ==================================================


def configure_transaction(repository):

    repository.session.execute(
        text("SET LOCAL lock_timeout = '20s'")
    )

    repository.session.execute(
        text("SET LOCAL statement_timeout = '30s'")
    )

    return repository.session.execute(
        text("SELECT pg_backend_pid()")
    ).scalar_one()


# ==================================================
# Observe actual PostgreSQL lock contention
# ==================================================


def wait_for_database_block(
    session_factory,
    waiting_pid,
    blocking_pid,
):

    deadline = monotonic() + WAIT_TIMEOUT

    with session_factory() as session:

        session.execute(
            text(
                "SET LOCAL statement_timeout = '5s'"
            )
        )

        while monotonic() < deadline:

            blocking_pids = session.execute(
                text(
                    "SELECT pg_blocking_pids(:pid)"
                ),
                {"pid": waiting_pid},
            ).scalar_one()

            if blocking_pid in blocking_pids:

                return True

            sleep(0.05)

    return False


# ==================================================
# Controlled execution of competing operations
# ==================================================


def run_serialized_operations(
    repository_class,
    first_operation,
    second_operation,
    session_factory,
    monkeypatch,
):

    first_lock_acquired = Event()
    second_lock_requested = Event()
    release_first_worker = Event()

    observation_lock = Lock()

    backend_pids = {}

    original_get_for_update = (
        repository_class.get_for_update
    )

    def controlled_get_for_update(
        repository,
        *args,
        **kwargs,
    ):

        backend_pid = configure_transaction(
            repository
        )

        with observation_lock:

            worker_number = len(backend_pids) + 1

            backend_pids[worker_number] = (
                backend_pid
            )

        if worker_number == 1:

            record = original_get_for_update(
                repository,
                *args,
                **kwargs,
            )

            assert record is not None

            first_lock_acquired.set()

            assert release_first_worker.wait(
                timeout=25
            ), "First worker release timed out"

            return record

        assert worker_number == 2

        second_lock_requested.set()

        return original_get_for_update(
            repository,
            *args,
            **kwargs,
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            repository_class,
            "get_for_update",
            controlled_get_for_update,
        )

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            first_future = executor.submit(
                first_operation
            )

            try:

                assert first_lock_acquired.wait(
                    timeout=WAIT_TIMEOUT
                ), "First worker did not acquire lock"

                second_future = executor.submit(
                    second_operation
                )

                assert second_lock_requested.wait(
                    timeout=WAIT_TIMEOUT
                ), "Second worker did not request lock"

                with observation_lock:

                    first_pid = backend_pids[1]
                    second_pid = backend_pids[2]

                assert first_pid != second_pid

                assert wait_for_database_block(
                    session_factory,
                    waiting_pid=second_pid,
                    blocking_pid=first_pid,
                ), "Expected database blocking not observed"

                assert not second_future.done()

            finally:

                release_first_worker.set()

            first_result = first_future.result(
                timeout=FUTURE_TIMEOUT
            )

            second_result = second_future.result(
                timeout=FUTURE_TIMEOUT
            )

    return first_result, second_result


# ==================================================
# Concurrent independent uploads
# ==================================================


def run_concurrent_uploads(
    requests,
    document_service_factory,
    monkeypatch,
):

    barrier = Barrier(len(requests))

    original_get_for_update = (
        OEMProductRepository.get_for_update
    )

    def configured_get_for_update(
        repository,
        *args,
        **kwargs,
    ):

        configure_transaction(repository)

        return original_get_for_update(
            repository,
            *args,
            **kwargs,
        )

    def worker(request):

        try:

            service = document_service_factory()

            barrier.wait(
                timeout=BARRIER_TIMEOUT
            )

            return service.upload_document(
                request
            )

        except Exception:

            barrier.abort()

            raise

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "get_for_update",
            configured_get_for_update,
        )

        with ThreadPoolExecutor(
            max_workers=len(requests)
        ) as executor:

            futures = [
                executor.submit(
                    worker,
                    request,
                )
                for request in requests
            ]

            try:

                return [
                    future.result(
                        timeout=FUTURE_TIMEOUT
                    )
                    for future in futures
                ]

            finally:

                barrier.abort()


# ==================================================
# Verify database and physical file consistency
# ==================================================


def assert_storage_consistency(
    get_documents,
    upload_directory,
    expected_contents,
):

    documents = get_documents()

    assert len(documents) == len(
        expected_contents
    )

    assert {
        document.id
        for document in documents
    } == set(expected_contents)

    expected_paths = set()

    for document in documents:

        path = (
            upload_directory / document.file_path
        )

        assert path.is_file()

        assert path.read_bytes() == (
            expected_contents[document.id]
        )

        assert path.stem == str(document.id)

        expected_paths.add(path.resolve())

    actual_paths = {
        path.resolve()
        for path in upload_directory.rglob("*")
        if path.is_file()
    }

    assert actual_paths == expected_paths


# ==================================================
# Committed document fixture
# ==================================================


@pytest.fixture
def committed_document(
    catalogue,
    document_service_factory,
):

    _, create_product, _ = catalogue

    product = create_product()

    content = generate_pdf(
        "Original enterprise storage specification"
    )

    service = document_service_factory()

    document = service.upload_document(
        make_request(
            product.id,
            content,
        )
    )

    return product, document, content


# ==================================================
# COD-001: Identical files for the same product
# ==================================================


def test_concurrent_identical_uploads(
    catalogue,
    document_service_factory,
    concurrent_session_factory,
    upload_directory,
    monkeypatch,
):

    _, create_product, get_documents = catalogue

    product = create_product()

    content = generate_pdf(
        "Storage capacity: 100 TB"
    )

    first_request = make_request(
        product.id,
        content,
        "employee_one.pdf",
    )

    second_request = make_request(
        product.id,
        content,
        "employee_two.pdf",
    )

    def first_operation():

        return document_service_factory().upload_document(
            first_request
        )

    def second_operation():

        with pytest.raises(DuplicateResourceError):

            document_service_factory().upload_document(
                second_request
            )

        return "duplicate"

    first, second = run_serialized_operations(
        OEMProductRepository,
        first_operation,
        second_operation,
        concurrent_session_factory,
        monkeypatch,
    )

    assert second == "duplicate"

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {first.id: content},
    )


# ==================================================
# COD-002: Different files for the same product
# ==================================================


def test_concurrent_different_uploads(
    catalogue,
    document_service_factory,
    concurrent_session_factory,
    upload_directory,
    monkeypatch,
):

    _, create_product, get_documents = catalogue

    product = create_product()

    first_content = generate_pdf(
        "Storage capacity: 100 TB"
    )

    second_content = generate_pdf(
        "Storage capacity: 200 TB"
    )

    def first_operation():

        return document_service_factory().upload_document(
            make_request(
                product.id,
                first_content,
                "first.pdf",
            )
        )

    def second_operation():

        return document_service_factory().upload_document(
            make_request(
                product.id,
                second_content,
                "second.pdf",
            )
        )

    first, second = run_serialized_operations(
        OEMProductRepository,
        first_operation,
        second_operation,
        concurrent_session_factory,
        monkeypatch,
    )

    assert first.id != second.id

    assert first.file_hash != second.file_hash

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {
            first.id: first_content,
            second.id: second_content,
        },
    )


# ==================================================
# COD-003: Identical files for different products
# ==================================================


def test_concurrent_uploads_different_products(
    catalogue,
    document_service_factory,
    upload_directory,
    monkeypatch,
):

    _, create_product, get_documents = catalogue

    first_product = create_product()
    second_product = create_product()

    content = generate_pdf(
        "Shared technical specification"
    )

    first, second = run_concurrent_uploads(
        [
            make_request(
                first_product.id,
                content,
            ),
            make_request(
                second_product.id,
                content,
            ),
        ],
        document_service_factory,
        monkeypatch,
    )

    assert first.id != second.id

    assert first.product_id != second.product_id

    assert first.file_hash == second.file_hash

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {
            first.id: content,
            second.id: content,
        },
    )


# ==================================================
# COD-004: Product deactivation wins before upload
# ==================================================


def test_product_deactivation_before_upload(
    catalogue,
    document_service_factory,
    concurrent_session_factory,
    upload_directory,
    monkeypatch,
):

    product_service, create_product, get_documents = (
        catalogue
    )

    product = create_product()

    request = make_request(
        product.id,
        generate_pdf("Technical specification"),
    )

    def first_operation():

        return product_service.deactivate_product(
            product.id
        )

    def second_operation():

        with pytest.raises(InvalidStateError):

            document_service_factory().upload_document(
                request
            )

        return "rejected"

    first, second = run_serialized_operations(
        OEMProductRepository,
        first_operation,
        second_operation,
        concurrent_session_factory,
        monkeypatch,
    )

    assert first.is_active is False

    assert second == "rejected"

    assert product_service.get_product(
        product.id
    ).is_active is False

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {},
    )


# ==================================================
# COD-005: Upload wins before product deactivation
# ==================================================


def test_upload_before_product_deactivation(
    catalogue,
    document_service_factory,
    concurrent_session_factory,
    upload_directory,
    monkeypatch,
):

    product_service, create_product, get_documents = (
        catalogue
    )

    product = create_product()

    content = generate_pdf(
        "Technical specification"
    )

    request = make_request(
        product.id,
        content,
    )

    def first_operation():

        return document_service_factory().upload_document(
            request
        )

    def second_operation():

        return product_service.deactivate_product(
            product.id
        )

    first, second = run_serialized_operations(
        OEMProductRepository,
        first_operation,
        second_operation,
        concurrent_session_factory,
        monkeypatch,
    )

    assert second.is_active is False

    service = document_service_factory()

    stored = service.get_document(first.id)

    assert stored.is_active is True

    assert stored.product_id == product.id

    assert service.verify_document_integrity(
        first.id
    ).is_valid is True

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {first.id: content},
    )


# ==================================================
# COD-006: Concurrent updates to different fields
# ==================================================


def test_concurrent_metadata_updates_different_fields(
    catalogue,
    committed_document,
    document_service_factory,
    concurrent_session_factory,
    upload_directory,
    monkeypatch,
):

    _, _, get_documents = catalogue

    _, original, content = committed_document

    def first_operation():

        return document_service_factory().update_document(
            original.id,
            OEMDocumentUpdate(
                document_version="2.0"
            ),
        )

    def second_operation():

        return document_service_factory().update_document(
            original.id,
            OEMDocumentUpdate(
                source_url="https://example.com/updated"
            ),
        )

    first, second = run_serialized_operations(
        OEMDocumentRepository,
        first_operation,
        second_operation,
        concurrent_session_factory,
        monkeypatch,
    )

    assert first.document_version == "2.0"

    assert first.source_url == original.source_url

    assert second.document_version == "2.0"

    assert second.source_url == (
        "https://example.com/updated"
    )

    final = document_service_factory().get_document(
        original.id
    )

    assert final.model_dump() == second.model_dump()

    assert final.file_hash == original.file_hash

    assert final.uploaded_at == original.uploaded_at

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {original.id: content},
    )


# ==================================================
# COD-007: Concurrent updates to the same field
# ==================================================


def test_concurrent_metadata_updates_same_field(
    catalogue,
    committed_document,
    document_service_factory,
    concurrent_session_factory,
    upload_directory,
    monkeypatch,
):

    _, _, get_documents = catalogue

    _, original, content = committed_document

    def first_operation():

        return document_service_factory().update_document(
            original.id,
            OEMDocumentUpdate(
                document_version="2.0"
            ),
        )

    def second_operation():

        return document_service_factory().update_document(
            original.id,
            OEMDocumentUpdate(
                document_version="3.0"
            ),
        )

    first, second = run_serialized_operations(
        OEMDocumentRepository,
        first_operation,
        second_operation,
        concurrent_session_factory,
        monkeypatch,
    )

    assert first.document_version == "2.0"

    assert second.document_version == "3.0"

    final = document_service_factory().get_document(
        original.id
    )

    assert final.model_dump() == second.model_dump()

    assert final.source_url == original.source_url

    assert final.file_hash == original.file_hash

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {original.id: content},
    )


# ==================================================
# COD-008: Concurrent deactivation and activation
# ==================================================


def test_concurrent_deactivation_and_activation(
    catalogue,
    committed_document,
    document_service_factory,
    concurrent_session_factory,
    upload_directory,
    monkeypatch,
):

    _, _, get_documents = catalogue

    _, original, content = committed_document

    def first_operation():

        return document_service_factory().deactivate_document(
            original.id
        )

    def second_operation():

        return document_service_factory().activate_document(
            original.id
        )

    first, second = run_serialized_operations(
        OEMDocumentRepository,
        first_operation,
        second_operation,
        concurrent_session_factory,
        monkeypatch,
    )

    assert first.is_active is False

    assert second.is_active is True

    final = document_service_factory().get_document(
        original.id
    )

    assert final.is_active is True

    assert final.model_dump() == second.model_dump()

    assert final.status == original.status

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {original.id: content},
    )


# ==================================================
# COD-009: Concurrent repeated deactivation
# ==================================================


def test_concurrent_repeated_deactivation(
    catalogue,
    committed_document,
    document_service_factory,
    concurrent_session_factory,
    upload_directory,
    monkeypatch,
):

    _, _, get_documents = catalogue

    _, original, content = committed_document

    def deactivate():

        return document_service_factory().deactivate_document(
            original.id
        )

    first, second = run_serialized_operations(
        OEMDocumentRepository,
        deactivate,
        deactivate,
        concurrent_session_factory,
        monkeypatch,
    )

    assert first.is_active is False

    assert second.is_active is False

    assert first.updated_at == second.updated_at

    final = document_service_factory().get_document(
        original.id
    )

    assert final.model_dump() == second.model_dump()

    assert final.status == original.status

    assert final.file_hash == original.file_hash

    assert_storage_consistency(
        get_documents,
        upload_directory,
        {original.id: content},
    )
