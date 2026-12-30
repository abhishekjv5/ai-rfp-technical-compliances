
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, Lock
from time import monotonic, sleep
from uuid import uuid4

import pytest

from sqlalchemy import delete, event, func, select, text
from sqlalchemy.orm import sessionmaker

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
# Isolated lifecycle test catalogue
# ==================================================

@pytest.fixture
def test_catalogue(concurrent_session_factory):

    prefix = f"LifecycleConcurrency-{uuid4().hex}-"

    service = OEMProductService(
        session_factory=concurrent_session_factory,
    )

    def create_product(
        model_name="PowerStore 1200T",
        is_active=True,
    ):

        product = service.create_product(
            OEMProductCreate(
                manufacturer=f"{prefix}Dell",
                model_name=model_name,
                product_family="PowerStore",
                category="Storage",
                description="Original description",
                official_url=(
                    "https://example.com/original"
                ),
            )
        )

        if not is_active:

            product = service.deactivate_product(
                product.id
            )

        return product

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
# Observe OEM product SQL UPDATE statements
# ==================================================

@pytest.fixture
def update_monitor(test_engine):

    statements = []

    observation_lock = Lock()

    def before_cursor_execute(
        conn,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):

        normalized_statement = (
            " ".join(statement.upper().split())
        )

        if normalized_statement.startswith(
            "UPDATE OEM_PRODUCTS "
        ):

            with observation_lock:

                statements.append(statement)

    def reset():

        with observation_lock:

            statements.clear()

    def count():

        with observation_lock:

            return len(statements)

    event.listen(
        test_engine,
        "before_cursor_execute",
        before_cursor_execute,
    )

    try:

        yield reset, count

    finally:

        event.remove(
            test_engine,
            "before_cursor_execute",
            before_cursor_execute,
        )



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
# Verify actual PostgreSQL blocking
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
# Execute a product service operation
# ==================================================

def execute_operation(
    session_factory,
    product_id,
    operation,
    request=None,
):

    service = OEMProductService(
        session_factory=session_factory,
    )

    if operation == "activate":

        return service.activate_product(
            product_id
        )

    if operation == "deactivate":

        return service.deactivate_product(
            product_id
        )

    if operation == "update":

        assert isinstance(
            request,
            OEMProductUpdate,
        )

        return service.update_product(
            product_id=product_id,
            request=request,
        )

    raise ValueError(
        f"Unsupported test operation: {operation}"
    )



# ==================================================
# Serialized operations on the same product
# ==================================================

def run_serialized_operations(
    product_id,
    first_operation,
    second_operation,
    session_factory,
    monkeypatch,
    first_request=None,
    second_request=None,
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
                execute_operation,
                session_factory,
                product_id,
                first_operation,
                first_request,
            )

            try:

                assert first_lock_acquired.wait(
                    timeout=WAIT_TIMEOUT,
                ), "First worker did not acquire lock"

                second_future = executor.submit(
                    execute_operation,
                    session_factory,
                    product_id,
                    second_operation,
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
# Verify lifecycle metadata preservation
# ==================================================

def assert_metadata_preserved(
    original,
    current,
):

    excluded_fields = {
        "is_active",
        "updated_at",
    }

    assert current.model_dump(
        exclude=excluded_fields,
    ) == original.model_dump(
        exclude=excluded_fields,
    )



# ==================================================
# CLC-001, CLC-002, CLC-008, CLC-009:
# Concurrent lifecycle idempotency
# ==================================================

@pytest.mark.parametrize(
    "initial_state,operation,expected_state,"
    "expected_updates",
    [
        (True, "deactivate", False, 1),
        (False, "activate", True, 1),
        (False, "deactivate", False, 0),
        (True, "activate", True, 0),
    ],
    ids=[
        "concurrent-deactivation",
        "concurrent-activation",
        "already-inactive",
        "already-active",
    ],
)
def test_concurrent_lifecycle_idempotency(
    concurrent_session_factory,
    test_catalogue,
    update_monitor,
    monkeypatch,
    initial_state,
    operation,
    expected_state,
    expected_updates,
):

    service, create_product, get_products = (
        test_catalogue
    )

    reset_updates, count_updates = (
        update_monitor
    )

    original = create_product(
        is_active=initial_state,
    )

    assert original.is_active is initial_state

    reset_updates()

    first, second = run_serialized_operations(
        product_id=original.id,
        first_operation=operation,
        second_operation=operation,
        session_factory=concurrent_session_factory,
        monkeypatch=monkeypatch,
    )

    assert first.id == original.id

    assert second.id == original.id

    assert first.is_active is expected_state

    assert second.is_active is expected_state

    assert count_updates() == expected_updates

    # The second operation must not modify
    # the state or timestamp again.

    assert first.model_dump() == (
        second.model_dump()
    )

    final = service.get_product(
        original.id
    )

    assert final.model_dump() == (
        second.model_dump()
    )

    assert_metadata_preserved(
        original,
        final,
    )

    if expected_updates == 0:

        assert final.model_dump() == (
            original.model_dump()
        )

    assert len(get_products()) == 1



# ==================================================
# CLC-003 and CLC-004:
# Conflicting lifecycle operations
# ==================================================

@pytest.mark.parametrize(
    "initial_state,first_operation,"
    "second_operation,intermediate_state,"
    "final_state",
    [
        (
            True,
            "deactivate",
            "activate",
            False,
            True,
        ),
        (
            False,
            "activate",
            "deactivate",
            True,
            False,
        ),
    ],
    ids=[
        "deactivate-then-activate",
        "activate-then-deactivate",
    ],
)
def test_concurrent_conflicting_lifecycle(
    concurrent_session_factory,
    test_catalogue,
    update_monitor,
    monkeypatch,
    initial_state,
    first_operation,
    second_operation,
    intermediate_state,
    final_state,
):

    service, create_product, get_products = (
        test_catalogue
    )

    reset_updates, count_updates = (
        update_monitor
    )

    original = create_product(
        is_active=initial_state,
    )

    reset_updates()

    first, second = run_serialized_operations(
        product_id=original.id,
        first_operation=first_operation,
        second_operation=second_operation,
        session_factory=concurrent_session_factory,
        monkeypatch=monkeypatch,
    )

    assert first.id == original.id

    assert second.id == original.id

    assert first.is_active is intermediate_state

    assert second.is_active is final_state

    assert count_updates() == 2

    final = service.get_product(
        original.id
    )

    assert final.model_dump() == (
        second.model_dump()
    )

    assert final.is_active is initial_state

    assert_metadata_preserved(
        original,
        first,
    )

    assert_metadata_preserved(
        original,
        second,
    )

    assert len(get_products()) == 1



# ==================================================
# CLC-005 and CLC-006:
# Concurrent metadata and lifecycle operations
# ==================================================

@pytest.mark.parametrize(
    "first_operation,second_operation",
    [
        ("update", "deactivate"),
        ("deactivate", "update"),
    ],
    ids=[
        "update-then-deactivate",
        "deactivate-then-update",
    ],
)
def test_concurrent_metadata_and_lifecycle(
    concurrent_session_factory,
    test_catalogue,
    update_monitor,
    monkeypatch,
    first_operation,
    second_operation,
):

    service, create_product, get_products = (
        test_catalogue
    )

    reset_updates, count_updates = (
        update_monitor
    )

    original = create_product(
        is_active=True,
    )

    update_request = OEMProductUpdate(
        description=(
            "Updated enterprise storage description"
        ),
        official_url=(
            "https://example.com/updated"
        ),
    )

    first_request = (
        update_request
        if first_operation == "update"
        else None
    )

    second_request = (
        update_request
        if second_operation == "update"
        else None
    )

    reset_updates()

    first, second = run_serialized_operations(
        product_id=original.id,
        first_operation=first_operation,
        second_operation=second_operation,
        first_request=first_request,
        second_request=second_request,
        session_factory=concurrent_session_factory,
        monkeypatch=monkeypatch,
    )

    assert first.id == original.id

    assert second.id == original.id

    if first_operation == "update":

        assert first.is_active is True

        assert first.description == (
            update_request.description
        )

        assert first.official_url == (
            update_request.official_url
        )

    else:

        assert first.is_active is False

        assert_metadata_preserved(
            original,
            first,
        )

    assert second.is_active is False

    assert second.description == (
        update_request.description
    )

    assert second.official_url == (
        update_request.official_url
    )

    assert count_updates() == 2

    final = service.get_product(
        original.id
    )

    assert final.model_dump() == (
        second.model_dump()
    )

    excluded_fields = {
        "description",
        "official_url",
        "is_active",
        "updated_at",
    }

    assert final.model_dump(
        exclude=excluded_fields,
    ) == original.model_dump(
        exclude=excluded_fields,
    )

    assert len(get_products()) == 1



# ==================================================
# CLC-007: Independent product lifecycle operations
# ==================================================

def test_concurrent_independent_lifecycle(
    concurrent_session_factory,
    test_catalogue,
    update_monitor,
    monkeypatch,
):

    service, create_product, get_products = (
        test_catalogue
    )

    reset_updates, count_updates = (
        update_monitor
    )

    first = create_product(
        model_name="PowerStore 1200T",
        is_active=True,
    )

    second = create_product(
        model_name="PowerStore 3200T",
        is_active=False,
    )

    assert first.id != second.id

    barrier = Barrier(2)

    observation_lock = Lock()

    backend_pids = []

    locked_product_ids = []

    original_get_for_update = (
        OEMProductRepository.get_for_update
    )

    def synchronized_get_for_update(
        repository,
        *args,
        **kwargs,
    ):

        backend_pid = configure_transaction(
            repository
        )

        product = original_get_for_update(
            repository,
            *args,
            **kwargs,
        )

        assert product is not None

        with observation_lock:

            backend_pids.append(
                backend_pid
            )

            locked_product_ids.append(
                product.id
            )

        barrier.wait(
            timeout=BARRIER_TIMEOUT,
        )

        return product

    def worker(product_id, operation):

        try:

            return execute_operation(
                concurrent_session_factory,
                product_id,
                operation,
            )

        except Exception:

            barrier.abort()

            raise

    reset_updates()

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "get_for_update",
            synchronized_get_for_update,
        )

        with ThreadPoolExecutor(
            max_workers=2,
        ) as executor:

            first_future = executor.submit(
                worker,
                first.id,
                "deactivate",
            )

            second_future = executor.submit(
                worker,
                second.id,
                "activate",
            )

            try:

                first_response = (
                    first_future.result(
                        timeout=FUTURE_TIMEOUT,
                    )
                )

                second_response = (
                    second_future.result(
                        timeout=FUTURE_TIMEOUT,
                    )
                )

            finally:

                barrier.abort()

    assert len(backend_pids) == 2

    assert len(set(backend_pids)) == 2

    assert len(locked_product_ids) == 2

    assert set(locked_product_ids) == {
        first.id,
        second.id,
    }

    assert first_response.is_active is False

    assert second_response.is_active is True

    assert count_updates() == 2

    final_first = service.get_product(
        first.id
    )

    final_second = service.get_product(
        second.id
    )

    assert final_first.model_dump() == (
        first_response.model_dump()
    )

    assert final_second.model_dump() == (
        second_response.model_dump()
    )

    assert_metadata_preserved(
        first,
        final_first,
    )

    assert_metadata_preserved(
        second,
        final_second,
    )

    products = get_products()

    assert len(products) == 2

    assert sum(
        product.is_active
        for product in products
    ) == 1
