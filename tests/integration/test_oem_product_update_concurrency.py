
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock
from time import monotonic, sleep
from uuid import uuid4

import pytest

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.core.exceptions import (
    DatabaseOperationError,
    DuplicateResourceError,
)

from backend.models.oem_product import OEMProduct

from backend.repositories.oem_product_repository import (
    OEMProductRepository,
)

from backend.schemas.oem_product import (
    OEMProductCreate,
    OEMProductUpdate,
)

from backend.services.oem_product_service import (
    OEMProductService,
)


pytestmark = [
    pytest.mark.integration,
    pytest.mark.concurrency,
]


PRODUCT_UNIQUE_INDEX = (
    "uq_oem_products_manufacturer_model_ci"
)

WAIT_TIMEOUT = 10

BARRIER_TIMEOUT = 15

FUTURE_TIMEOUT = 45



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
# Isolated product catalogue
# ==================================================

@pytest.fixture
def test_catalogue(concurrent_session_factory):

    prefix = f"UpdateConcurrency-{uuid4().hex}-"

    service = OEMProductService(
        session_factory=concurrent_session_factory,
    )

    def create_product(
        manufacturer="Dell",
        model_name="PowerStore 1200T",
    ):

        return service.create_product(
            OEMProductCreate(
                manufacturer=f"{prefix}{manufacturer}",
                model_name=model_name,
                category="Storage",
                description="Original description",
                official_url=(
                    "https://example.com/original"
                ),
            )
        )

    def catalogue_condition():

        return func.lower(
            OEMProduct.manufacturer
        ).startswith(
            prefix.lower(),
            autoescape=True,
        )

    def get_products():

        with concurrent_session_factory() as session:

            statement = (
                select(OEMProduct)
                .where(catalogue_condition())
                .order_by(OEMProduct.id)
            )

            return list(
                session.scalars(statement).all()
            )

    try:

        yield service, create_product, get_products

    finally:

        with concurrent_session_factory.begin() as session:

            session.execute(
                delete(OEMProduct).where(
                    catalogue_condition()
                )
            )

        assert get_products() == []



# ==================================================
# Configure transaction timeouts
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
# Observe actual PostgreSQL blocking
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
# Controlled same-product concurrent updates
# ==================================================

def run_serialized_updates(
    product_id,
    first_request,
    second_request,
    session_factory,
    monkeypatch,
):

    first_lock_acquired = Event()

    second_lock_requested = Event()

    release_first_worker = Event()

    observation_lock = Lock()

    backend_pids = {}

    original_get_for_update = (
        OEMProductRepository.get_for_update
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

            product = original_get_for_update(
                repository,
                *args,
                **kwargs,
            )

            assert product is not None

            first_lock_acquired.set()

            assert release_first_worker.wait(
                timeout=25,
            ), "First worker release timed out"

            return product

        assert worker_number == 2

        second_lock_requested.set()

        return original_get_for_update(
            repository,
            *args,
            **kwargs,
        )

    def update_product(request):

        service = OEMProductService(
            session_factory=session_factory,
        )

        return service.update_product(
            product_id=product_id,
            request=request,
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "get_for_update",
            controlled_get_for_update,
        )

        with ThreadPoolExecutor(
            max_workers=2,
        ) as executor:

            first_future = executor.submit(
                update_product,
                first_request,
            )

            try:

                assert first_lock_acquired.wait(
                    timeout=WAIT_TIMEOUT,
                ), "First worker did not acquire lock"

                second_future = executor.submit(
                    update_product,
                    second_request,
                )

                assert second_lock_requested.wait(
                    timeout=WAIT_TIMEOUT,
                ), "Second worker did not request lock"

                with observation_lock:

                    first_pid = backend_pids[1]

                    second_pid = backend_pids[2]

                assert first_pid != second_pid

                assert wait_for_database_block(
                    session_factory=session_factory,
                    waiting_pid=second_pid,
                    blocking_pid=first_pid,
                ), "Expected database blocking not observed"

                assert not second_future.done()

            finally:

                release_first_worker.set()

            first_response = first_future.result(
                timeout=FUTURE_TIMEOUT,
            )

            second_response = second_future.result(
                timeout=FUTURE_TIMEOUT,
            )

    return first_response, second_response



# ==================================================
# CUP-001: Same product, different fields
# ==================================================

def test_concurrent_updates_different_fields(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    service, create_product, get_products = (
        test_catalogue
    )

    original = create_product()

    first_request = OEMProductUpdate(
        description="Enterprise storage system",
    )

    second_request = OEMProductUpdate(
        official_url="https://example.com/updated",
    )

    first, second = run_serialized_updates(
        product_id=original.id,
        first_request=first_request,
        second_request=second_request,
        session_factory=concurrent_session_factory,
        monkeypatch=monkeypatch,
    )

    assert first.id == original.id

    assert second.id == original.id

    assert first.description == (
        "Enterprise storage system"
    )

    assert first.official_url == (
        original.official_url
    )

    assert second.description == (
        "Enterprise storage system"
    )

    assert second.official_url == (
        "https://example.com/updated"
    )

    final = service.get_product(original.id)

    assert final.model_dump() == (
        second.model_dump()
    )

    assert final.manufacturer == (
        original.manufacturer
    )

    assert final.model_name == original.model_name

    assert final.category == original.category

    assert final.is_active == original.is_active

    assert final.created_at == original.created_at

    assert len(get_products()) == 1



# ==================================================
# CUP-002: Same product, same field
# ==================================================

def test_concurrent_updates_same_field(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    service, create_product, get_products = (
        test_catalogue
    )

    original = create_product()

    first_request = OEMProductUpdate(
        description="First employee description",
    )

    second_request = OEMProductUpdate(
        description="Second employee description",
    )

    first, second = run_serialized_updates(
        product_id=original.id,
        first_request=first_request,
        second_request=second_request,
        session_factory=concurrent_session_factory,
        monkeypatch=monkeypatch,
    )

    assert first.description == (
        "First employee description"
    )

    assert second.description == (
        "Second employee description"
    )

    final = service.get_product(original.id)

    assert final.description == (
        "Second employee description"
    )

    assert final.model_dump() == (
        second.model_dump()
    )

    assert final.official_url == (
        original.official_url
    )

    assert final.manufacturer == (
        original.manufacturer
    )

    assert final.model_name == original.model_name

    assert final.created_at == original.created_at

    assert len(get_products()) == 1



# ==================================================
# Concurrent updates to independent product rows
# ==================================================

def run_concurrent_identity_updates(
    operations,
    session_factory,
    monkeypatch,
):

    worker_count = len(operations)

    barrier = Barrier(worker_count)

    observation_lock = Lock()

    backend_pids = []

    original_get_by_identity = (
        OEMProductRepository.get_by_identity
    )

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

    def synchronized_get_by_identity(
        repository,
        *args,
        **kwargs,
    ):

        backend_pid = repository.session.execute(
            text("SELECT pg_backend_pid()")
        ).scalar_one()

        existing_product = original_get_by_identity(
            repository,
            *args,
            **kwargs,
        )

        assert existing_product is None

        with observation_lock:

            backend_pids.append(backend_pid)

        barrier.wait(
            timeout=BARRIER_TIMEOUT,
        )

        return existing_product

    def update_product(operation):

        product_id, request = operation

        service = OEMProductService(
            session_factory=session_factory,
        )

        try:

            response = service.update_product(
                product_id=product_id,
                request=request,
            )

            return "success", product_id, response

        except DuplicateResourceError as exc:

            return "duplicate", product_id, exc

        except Exception:

            barrier.abort()

            raise

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "get_for_update",
            configured_get_for_update,
        )

        patch.setattr(
            OEMProductRepository,
            "get_by_identity",
            synchronized_get_by_identity,
        )

        with ThreadPoolExecutor(
            max_workers=worker_count,
        ) as executor:

            futures = [
                executor.submit(
                    update_product,
                    operation,
                )
                for operation in operations
            ]

            try:

                outcomes = [
                    future.result(
                        timeout=FUTURE_TIMEOUT,
                    )
                    for future in futures
                ]

            finally:

                barrier.abort()

    assert len(backend_pids) == worker_count

    assert len(set(backend_pids)) == worker_count

    return outcomes



# ==================================================
# Verify actual PostgreSQL uniqueness violation
# ==================================================

def assert_database_duplicate(error):

    assert isinstance(
        error,
        DuplicateResourceError,
    )

    database_error = error.__cause__

    assert isinstance(
        database_error,
        DatabaseOperationError,
    )

    integrity_error = database_error.__cause__

    assert isinstance(
        integrity_error,
        IntegrityError,
    )

    assert integrity_error.orig.sqlstate == "23505"

    assert (
        integrity_error.orig.diag.constraint_name
        == PRODUCT_UNIQUE_INDEX
    )

    assert (
        integrity_error.orig.diag.table_name
        == "oem_products"
    )


# ==================================================
# Separate successful and duplicate updates
# ==================================================

def split_outcomes(outcomes):

    successful = [
        (product_id, value)
        for status, product_id, value in outcomes
        if status == "success"
    ]

    duplicates = [
        (product_id, value)
        for status, product_id, value in outcomes
        if status == "duplicate"
    ]

    assert (
        len(successful) + len(duplicates)
        == len(outcomes)
    )

    return successful, duplicates



# ==================================================
# CUP-003: Independent product identity updates
# ==================================================

def test_concurrent_independent_identity_updates(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    service, create_product, get_products = (
        test_catalogue
    )

    first = create_product(
        model_name="PowerStore 1200T",
    )

    second = create_product(
        model_name="PowerStore 3200T",
    )

    operations = [
        (
            first.id,
            OEMProductUpdate(
                model_name="PowerStore 1200T Gen2",
                description="First product updated",
            ),
        ),
        (
            second.id,
            OEMProductUpdate(
                model_name="PowerStore 3200T Gen2",
                description="Second product updated",
            ),
        ),
    ]

    outcomes = run_concurrent_identity_updates(
        operations,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 2

    assert duplicates == []

    updated_first = service.get_product(first.id)

    updated_second = service.get_product(second.id)

    assert updated_first.model_name == (
        "PowerStore 1200T Gen2"
    )

    assert updated_second.model_name == (
        "PowerStore 3200T Gen2"
    )

    assert updated_first.description == (
        "First product updated"
    )

    assert updated_second.description == (
        "Second product updated"
    )

    for product_id, response in successful:

        retrieved = service.get_product(product_id)

        assert retrieved.model_dump() == (
            response.model_dump()
        )

    assert len(get_products()) == 2



# ==================================================
# CUP-004 and CUP-005:
# Concurrent duplicate identity updates
# ==================================================

@pytest.mark.parametrize(
    "first_target,second_target",
    [
        (
            "PowerStore 5000T",
            "PowerStore 5000T",
        ),
        (
            "PowerStore 5000T",
            "POWERSTORE 5000T",
        ),
    ],
    ids=[
        "identical-target",
        "case-insensitive-target",
    ],
)
def test_concurrent_conflicting_identity_updates(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
    first_target,
    second_target,
):

    service, create_product, get_products = (
        test_catalogue
    )

    first = create_product(
        model_name="PowerStore 1200T",
    )

    second = create_product(
        model_name="PowerStore 3200T",
    )

    originals = {
        first.id: first,
        second.id: second,
    }

    requests = {
        first.id: OEMProductUpdate(
            model_name=first_target,
            description="First employee update",
        ),
        second.id: OEMProductUpdate(
            model_name=second_target,
            description="Second employee update",
        ),
    }

    operations = list(requests.items())

    outcomes = run_concurrent_identity_updates(
        operations,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 1

    assert len(duplicates) == 1

    winner_id, winner_response = successful[0]

    loser_id, duplicate_error = duplicates[0]

    assert winner_id != loser_id

    assert_database_duplicate(
        duplicate_error
    )

    winner = service.get_product(winner_id)

    loser = service.get_product(loser_id)

    assert winner.model_dump() == (
        winner_response.model_dump()
    )

    assert winner.model_name == (
        requests[winner_id].model_name
    )

    assert winner.description == (
        requests[winner_id].description
    )

    # The failed transaction must preserve
    # every field of the original product.

    assert loser.model_dump() == (
        originals[loser_id].model_dump()
    )

    products = get_products()

    assert len(products) == 2

    assert sum(
        product.model_name.lower()
        == "powerstore 5000t"
        for product in products
    ) == 1

    assert {
        product.id
        for product in products
    } == {
        first.id,
        second.id,
    }



# ==================================================
# CUP-006: Recovery after concurrent update failure
# ==================================================

def test_update_after_concurrent_failure(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    service, create_product, get_products = (
        test_catalogue
    )

    first = create_product(
        model_name="PowerStore 1200T",
    )

    second = create_product(
        model_name="PowerStore 3200T",
    )

    originals = {
        first.id: first,
        second.id: second,
    }

    operations = [
        (
            first.id,
            OEMProductUpdate(
                model_name="PowerStore 5000T",
            ),
        ),
        (
            second.id,
            OEMProductUpdate(
                model_name="PowerStore 5000T",
            ),
        ),
    ]

    outcomes = run_concurrent_identity_updates(
        operations,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 1

    assert len(duplicates) == 1

    winner_id, winner_response = successful[0]

    loser_id, duplicate_error = duplicates[0]

    assert_database_duplicate(
        duplicate_error
    )

    unchanged_loser = service.get_product(
        loser_id
    )

    assert unchanged_loser.model_dump() == (
        originals[loser_id].model_dump()
    )

    corrected = service.update_product(
        product_id=loser_id,
        request=OEMProductUpdate(
            model_name="PowerStore 9000T",
            description="Corrected employee update",
        ),
    )

    assert corrected.id == loser_id

    assert corrected.model_name == (
        "PowerStore 9000T"
    )

    assert corrected.description == (
        "Corrected employee update"
    )

    retrieved = service.get_product(loser_id)

    assert retrieved.model_dump() == (
        corrected.model_dump()
    )

    winner = service.get_product(winner_id)

    assert winner.model_dump() == (
        winner_response.model_dump()
    )

    products = get_products()

    assert len(products) == 2

    assert {
        product.model_name
        for product in products
    } == {
        "PowerStore 5000T",
        "PowerStore 9000T",
    }
