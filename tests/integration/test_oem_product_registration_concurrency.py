
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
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

from backend.schemas.oem_product import OEMProductCreate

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

    factory = sessionmaker(
        bind=test_engine,
        autoflush=False,
        expire_on_commit=False,
    )

    return factory



# ==================================================
# Unique test catalogue and targeted cleanup
# ==================================================

@pytest.fixture
def test_catalogue(concurrent_session_factory):

    prefix = f"ConcurrencyTest-{uuid4().hex}-"

    def build_request(
        manufacturer="Dell",
        model_name="PowerStore 1200T",
    ):

        return OEMProductCreate(
            manufacturer=f"{prefix}{manufacturer}",
            model_name=model_name,
            category="Storage",
            description="Concurrent registration test",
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

        yield build_request, get_products

    finally:

        with concurrent_session_factory.begin() as session:

            session.execute(
                delete(OEMProduct).where(
                    catalogue_condition()
                )
            )

        assert get_products() == []



# ==================================================
# Synchronized concurrent registration helper
# ==================================================

def run_concurrent_registrations(
    requests,
    session_factory,
    monkeypatch,
):

    worker_count = len(requests)

    barrier = Barrier(worker_count)

    observation_lock = Lock()

    backend_pids = []

    original_get_by_identity = (
        OEMProductRepository.get_by_identity
    )

    def synchronized_get_by_identity(
        repository,
        *args,
        **kwargs,
    ):

        # Bound database waits for this transaction.

        repository.session.execute(
            text("SET LOCAL lock_timeout = '20s'")
        )

        repository.session.execute(
            text("SET LOCAL statement_timeout = '30s'")
        )

        backend_pid = repository.session.execute(
            text("SELECT pg_backend_pid()")
        ).scalar_one()

        # Execute the real duplicate precheck.

        existing_product = original_get_by_identity(
            repository,
            *args,
            **kwargs,
        )

        assert existing_product is None

        with observation_lock:

            backend_pids.append(backend_pid)

        # Every worker must complete its precheck
        # before any worker can proceed to INSERT.

        barrier.wait(
            timeout=BARRIER_TIMEOUT,
        )

        return existing_product

    def register_product(request):

        service = OEMProductService(
            session_factory=session_factory,
        )

        try:

            response = service.create_product(
                request
            )

            return "success", response

        except DuplicateResourceError as exc:

            return "duplicate", exc

        except Exception:

            barrier.abort()

            raise

    with monkeypatch.context() as patch:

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
                    register_product,
                    request,
                )
                for request in requests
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

    # Verify that every worker used a different
    # PostgreSQL backend connection.

    assert len(backend_pids) == worker_count

    assert len(set(backend_pids)) == worker_count

    return outcomes



# ==================================================
# Verify actual database duplicate translation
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
# Separate successful and duplicate outcomes
# ==================================================

def split_outcomes(outcomes):

    successful = [
        value
        for status, value in outcomes
        if status == "success"
    ]

    duplicates = [
        value
        for status, value in outcomes
        if status == "duplicate"
    ]

    assert (
        len(successful) + len(duplicates)
        == len(outcomes)
    )

    return successful, duplicates



# ==================================================
# CON-001: Identical concurrent registration
# ==================================================

def test_concurrent_identical_registration(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    build_request, get_products = test_catalogue

    requests = [
        build_request(),
        build_request(),
    ]

    outcomes = run_concurrent_registrations(
        requests,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 1

    assert len(duplicates) == 1

    assert_database_duplicate(
        duplicates[0]
    )

    products = get_products()

    assert len(products) == 1

    assert products[0].id == successful[0].id

    assert products[0].is_active is True

    assert products[0].model_name == (
        "PowerStore 1200T"
    )



# ==================================================
# CON-002: Case-insensitive concurrent registration
# ==================================================

def test_concurrent_case_insensitive_registration(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    build_request, get_products = test_catalogue

    requests = [
        build_request(
            manufacturer="Dell",
            model_name="PowerStore 1200T",
        ),
        build_request(
            manufacturer="DELL",
            model_name="POWERSTORE 1200T",
        ),
    ]

    outcomes = run_concurrent_registrations(
        requests,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 1

    assert len(duplicates) == 1

    assert_database_duplicate(
        duplicates[0]
    )

    products = get_products()

    assert len(products) == 1

    assert products[0].id == successful[0].id

    assert (
        products[0].manufacturer
        == successful[0].manufacturer
    )

    assert (
        products[0].model_name
        == successful[0].model_name
    )

    assert (
        products[0].model_name.lower()
        == "powerstore 1200t"
    )



# ==================================================
# CON-003: Five concurrent identical registrations
# ==================================================

def test_five_concurrent_registrations(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    build_request, get_products = test_catalogue

    requests = [
        build_request()
        for _ in range(5)
    ]

    outcomes = run_concurrent_registrations(
        requests,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 1

    assert len(duplicates) == 4

    for error in duplicates:

        assert_database_duplicate(error)

    products = get_products()

    assert len(products) == 1

    assert products[0].id == successful[0].id



# ==================================================
# CON-004: Same manufacturer, different models
# ==================================================

def test_concurrent_different_models(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    build_request, get_products = test_catalogue

    requests = [
        build_request(
            manufacturer="Dell",
            model_name="PowerStore 1200T",
        ),
        build_request(
            manufacturer="Dell",
            model_name="PowerStore 3200T",
        ),
    ]

    outcomes = run_concurrent_registrations(
        requests,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 2

    assert duplicates == []

    products = get_products()

    assert len(products) == 2

    assert {
        product.model_name
        for product in products
    } == {
        "PowerStore 1200T",
        "PowerStore 3200T",
    }

    assert {
        product.id
        for product in products
    } == {
        response.id
        for response in successful
    }



# ==================================================
# CON-005: Different manufacturers, same model
# ==================================================

def test_concurrent_different_manufacturers(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    build_request, get_products = test_catalogue

    requests = [
        build_request(
            manufacturer="Manufacturer A",
            model_name="Enterprise X100",
        ),
        build_request(
            manufacturer="Manufacturer B",
            model_name="Enterprise X100",
        ),
    ]

    outcomes = run_concurrent_registrations(
        requests,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 2

    assert duplicates == []

    products = get_products()

    assert len(products) == 2

    assert len({
        product.manufacturer
        for product in products
    }) == 2

    assert {
        product.model_name
        for product in products
    } == {
        "Enterprise X100",
    }

    assert {
        product.id
        for product in products
    } == {
        response.id
        for response in successful
    }



# ==================================================
# CON-006: Recovery after concurrent failure
# ==================================================

def test_registration_after_concurrent_failure(
    concurrent_session_factory,
    test_catalogue,
    monkeypatch,
):

    build_request, get_products = test_catalogue

    requests = [
        build_request(),
        build_request(),
    ]

    outcomes = run_concurrent_registrations(
        requests,
        concurrent_session_factory,
        monkeypatch,
    )

    successful, duplicates = split_outcomes(
        outcomes
    )

    assert len(successful) == 1

    assert len(duplicates) == 1

    assert_database_duplicate(
        duplicates[0]
    )

    service = OEMProductService(
        session_factory=concurrent_session_factory,
    )

    new_product = service.create_product(
        build_request(
            model_name="PowerStore 3200T",
        )
    )

    retrieved = service.get_product(
        new_product.id
    )

    assert retrieved.model_dump() == (
        new_product.model_dump()
    )

    original = service.get_product(
        successful[0].id
    )

    assert original.model_dump() == (
        successful[0].model_dump()
    )

    products = get_products()

    assert len(products) == 2

    assert {
        product.id
        for product in products
    } == {
        successful[0].id,
        new_product.id,
    }
