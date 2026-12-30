
from types import SimpleNamespace

import pytest

from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
)

from backend.core.exceptions import (
    DatabaseOperationError,
    DuplicateResourceError,
)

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


pytestmark = pytest.mark.integration


# ==================================================
# Test constants
# ==================================================

PRODUCT_UNIQUE_INDEX = (
    "uq_oem_products_manufacturer_model_ci"
)


# ==================================================
# Service fixture
# ==================================================

@pytest.fixture
def service(test_session_factory):

    return OEMProductService(
        session_factory=test_session_factory,
    )


# ==================================================
# Product factory
# ==================================================

@pytest.fixture
def product_factory(service):

    def create(
        manufacturer="Dell Technologies",
        model_name="PowerStore 1200T",
        category="Storage",
    ):

        return service.create_product(
            OEMProductCreate(
                manufacturer=manufacturer,
                model_name=model_name,
                category=category,
            )
        )

    return create



# ==================================================
# Simulated PostgreSQL driver exception
# ==================================================

class SimulatedPostgresError(Exception):

    def __init__(
        self,
        sqlstate,
        constraint_name,
        table_name,
    ):

        super().__init__(
            "Simulated internal database error"
        )

        self.sqlstate = sqlstate

        self.diag = SimpleNamespace(
            constraint_name=constraint_name,
            table_name=table_name,
        )


# ==================================================
# Wrapped database exception factory
# ==================================================

def build_database_error(
    sqlstate="23505",
    constraint_name=PRODUCT_UNIQUE_INDEX,
    table_name="oem_products",
):

    driver_error = SimulatedPostgresError(
        sqlstate=sqlstate,
        constraint_name=constraint_name,
        table_name=table_name,
    )

    integrity_error = IntegrityError(
        statement="SIMULATED SQL STATEMENT",
        params={},
        orig=driver_error,
    )

    database_error = DatabaseOperationError(
        "The database operation could not be completed."
    )

    database_error.__cause__ = integrity_error

    return database_error



# ==================================================
# Exception classification tests
# ==================================================

def test_recognizes_product_unique_violation():

    error = build_database_error()

    assert (
        OEMProductService
        ._is_duplicate_product_error(error)
        is True
    )


@pytest.mark.parametrize(
    "sqlstate,constraint_name,table_name",
    [
        (
            "23503",
            PRODUCT_UNIQUE_INDEX,
            "oem_products",
        ),
        (
            "23502",
            PRODUCT_UNIQUE_INDEX,
            "oem_products",
        ),
        (
            "23514",
            PRODUCT_UNIQUE_INDEX,
            "oem_products",
        ),
        (
            "23505",
            "unrelated_unique_constraint",
            "oem_products",
        ),
        (
            "23505",
            PRODUCT_UNIQUE_INDEX,
            "oem_documents",
        ),
        (
            "23505",
            None,
            "oem_products",
        ),
    ],
)
def test_rejects_unrelated_integrity_violation(
    sqlstate,
    constraint_name,
    table_name,
):

    error = build_database_error(
        sqlstate=sqlstate,
        constraint_name=constraint_name,
        table_name=table_name,
    )

    assert (
        OEMProductService
        ._is_duplicate_product_error(error)
        is False
    )


def test_rejects_database_error_without_cause():

    error = DatabaseOperationError(
        "Unexpected database failure."
    )

    assert (
        OEMProductService
        ._is_duplicate_product_error(error)
        is False
    )



# ==================================================
# Actual database duplicate registration test
# ==================================================

def test_database_duplicate_registration_translation(
    service,
    product_factory,
    monkeypatch,
):

    original = product_factory()

    duplicate_request = OEMProductCreate(
        manufacturer="DELL TECHNOLOGIES",
        model_name="POWERSTORE 1200T",
        category="Storage",
    )

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "get_by_identity",
            lambda self, *args, **kwargs: None,
        )

        with pytest.raises(
            DuplicateResourceError
        ) as captured:

            service.create_product(
                duplicate_request
            )

    database_error = (
        captured.value.__cause__
    )

    assert isinstance(
        database_error,
        DatabaseOperationError,
    )

    integrity_error = (
        database_error.__cause__
    )

    assert isinstance(
        integrity_error,
        IntegrityError,
    )

    assert integrity_error.orig.sqlstate == (
        "23505"
    )

    assert (
        integrity_error.orig.diag.constraint_name
        == PRODUCT_UNIQUE_INDEX
    )

    assert (
        integrity_error.orig.diag.table_name
        == "oem_products"
    )

    catalogue = service.list_products(
        active_only=False,
    )

    assert catalogue.total == 1

    assert catalogue.items[0].id == (
        original.id
    )

    retrieved = service.get_product(
        original.id
    )

    assert retrieved.model_dump() == (
        original.model_dump()
    )



# ==================================================
# Actual database duplicate update test
# ==================================================

def test_database_duplicate_update_translation(
    service,
    product_factory,
    monkeypatch,
):

    first = product_factory(
        model_name="PowerStore 1200T",
    )

    second = product_factory(
        model_name="PowerStore 3200T",
    )

    update_request = OEMProductUpdate(
        model_name="POWERSTORE 1200T",
        description="This change must not persist",
    )

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "get_by_identity",
            lambda self, *args, **kwargs: None,
        )

        with pytest.raises(
            DuplicateResourceError
        ) as captured:

            service.update_product(
                product_id=second.id,
                request=update_request,
            )

    database_error = (
        captured.value.__cause__
    )

    assert isinstance(
        database_error,
        DatabaseOperationError,
    )

    integrity_error = (
        database_error.__cause__
    )

    assert isinstance(
        integrity_error,
        IntegrityError,
    )

    assert integrity_error.orig.sqlstate == (
        "23505"
    )

    assert (
        integrity_error.orig.diag.constraint_name
        == PRODUCT_UNIQUE_INDEX
    )

    assert (
        integrity_error.orig.diag.table_name
        == "oem_products"
    )

    retrieved_first = service.get_product(
        first.id
    )

    retrieved_second = service.get_product(
        second.id
    )

    assert retrieved_first.model_dump() == (
        first.model_dump()
    )

    assert retrieved_second.model_dump() == (
        second.model_dump()
    )

    assert service.list_products(
        active_only=False,
    ).total == 2



# ==================================================
# Unexpected database failure propagation
# ==================================================

@pytest.mark.parametrize(
    "failure_type",
    [
        "operational",
        "unrelated_integrity",
    ],
)
def test_unexpected_database_failure_propagates(
    service,
    monkeypatch,
    failure_type,
):

    if failure_type == "operational":

        original_error = OperationalError(
            statement="SIMULATED SQL",
            params={},
            orig=Exception(
                "Simulated connection failure"
            ),
        )

    else:

        original_error = IntegrityError(
            statement="SIMULATED SQL",
            params={},
            orig=SimulatedPostgresError(
                sqlstate="23505",
                constraint_name=(
                    "unrelated_unique_constraint"
                ),
                table_name="oem_products",
            ),
        )

    def raise_database_failure(
        self,
        *args,
        **kwargs,
    ):

        raise original_error

    request = OEMProductCreate(
        manufacturer="Dell Technologies",
        model_name="PowerStore 1200T",
        category="Storage",
    )

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "get_by_identity",
            raise_database_failure,
        )

        with pytest.raises(
            DatabaseOperationError
        ) as captured:

            service.create_product(
                request
            )

    assert type(captured.value) is (
        DatabaseOperationError
    )

    assert captured.value.__cause__ is (
        original_error
    )

    assert service.list_products(
        active_only=False,
    ).total == 0



# ==================================================
# Safe application error response tests
# ==================================================

def test_database_error_response_is_safe():

    error = build_database_error()

    response = error.to_dict()

    assert set(response) == {
        "error_code",
        "message",
    }

    assert response["message"] == (
        "The database operation could not be completed."
    )

    serialized = str(response)

    assert PRODUCT_UNIQUE_INDEX not in serialized

    assert (
        "SIMULATED SQL STATEMENT"
        not in serialized
    )

    assert (
        "Simulated internal database error"
        not in serialized
    )


def test_duplicate_error_response_is_safe(
    service,
    product_factory,
    monkeypatch,
):

    product_factory()

    request = OEMProductCreate(
        manufacturer="Dell Technologies",
        model_name="PowerStore 1200T",
        category="Storage",
    )

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "get_by_identity",
            lambda self, *args, **kwargs: None,
        )

        with pytest.raises(
            DuplicateResourceError
        ) as captured:

            service.create_product(
                request
            )

    response = captured.value.to_dict()

    assert set(response) == {
        "error_code",
        "message",
    }

    assert response["message"] == (
        "An OEM product with this "
        "manufacturer and model already exists."
    )

    serialized = str(response)

    assert PRODUCT_UNIQUE_INDEX not in serialized

    assert "23505" not in serialized

    assert "IntegrityError" not in serialized

    assert "INSERT INTO" not in serialized
