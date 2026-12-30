
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
)

from backend.core.exceptions import (
    DatabaseOperationError,
    ValidationError,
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
# Fixtures
# ==================================================

@pytest.fixture
def service(test_session_factory):

    return OEMProductService(
        session_factory=test_session_factory,
    )


@pytest.fixture
def product(service):

    request = OEMProductCreate(
        manufacturer="Dell Technologies",
        model_name="PowerStore 1200T",
        category="Storage",
        description="Original product description.",
    )

    return service.create_product(request)


@pytest.fixture
def database_blocked_service():

    def forbidden_session_factory():

        pytest.fail(
            "Invalid input must be rejected "
            "before opening a database session."
        )

    return OEMProductService(
        session_factory=forbidden_session_factory,
    )


# ==================================================
# GAP-001
# Maximum text length validation
# ==================================================

TEXT_BOUNDARIES = [
    (
        "search_products",
        "keyword",
        255,
    ),
    (
        "get_products_by_manufacturer",
        "manufacturer",
        255,
    ),
    (
        "get_products_by_category",
        "category",
        100,
    ),
]


@pytest.mark.parametrize(
    "method_name,parameter_name,max_length",
    TEXT_BOUNDARIES,
)
def test_overlength_text_rejected(
    database_blocked_service,
    method_name,
    parameter_name,
    max_length,
):

    method = getattr(
        database_blocked_service,
        method_name,
    )

    invalid_value = "A" * (max_length + 1)

    with pytest.raises(
        ValidationError,
        match=(
            f"cannot exceed "
            f"{max_length} characters"
        ),
    ):

        method(
            **{
                parameter_name: invalid_value,
            }
        )


@pytest.mark.parametrize(
    "method_name,parameter_name,max_length",
    TEXT_BOUNDARIES,
)
def test_maximum_text_length_accepted(
    service,
    method_name,
    parameter_name,
    max_length,
):

    method = getattr(
        service,
        method_name,
    )

    valid_value = "A" * max_length

    response = method(
        **{
            parameter_name: valid_value,
        }
    )

    assert response.total == 0
    assert response.items == []


# ==================================================
# GAP-002
# Unexpected database failures during update
# ==================================================

class SimulatedPostgresError(Exception):

    def __init__(
        self,
        sqlstate,
        constraint_name=None,
        table_name=None,
    ):

        super().__init__(
            "Simulated PostgreSQL failure."
        )

        self.sqlstate = sqlstate

        self.diag = SimpleNamespace(
            constraint_name=constraint_name,
            table_name=table_name,
        )


def build_sqlalchemy_error(error_type):

    if error_type == "operational":

        return OperationalError(
            statement="SIMULATED UPDATE",
            params={},
            orig=SimulatedPostgresError(
                sqlstate="08006",
            ),
        )

    if error_type == "unrelated_integrity":

        return IntegrityError(
            statement="SIMULATED UPDATE",
            params={},
            orig=SimulatedPostgresError(
                sqlstate="23505",
                constraint_name=(
                    "uq_unrelated_constraint"
                ),
                table_name="oem_products",
            ),
        )

    raise ValueError(
        f"Unsupported error type: {error_type}"
    )


@pytest.mark.parametrize(
    "error_type",
    [
        "operational",
        "unrelated_integrity",
    ],
)
def test_unexpected_update_database_failure(
    service,
    product,
    monkeypatch,
    error_type,
):

    original_product = service.get_product(
        product.id
    )

    original_error = build_sqlalchemy_error(
        error_type
    )

    failure_triggered = False

    def failing_refresh(
        self,
        *args,
        **kwargs,
    ):

        nonlocal failure_triggered

        failure_triggered = True

        raise original_error

    update_request = OEMProductUpdate(
        description=(
            "This change must not persist."
        ),
    )

    with monkeypatch.context() as patch:

        patch.setattr(
            OEMProductRepository,
            "refresh",
            failing_refresh,
        )

        with pytest.raises(
            DatabaseOperationError
        ) as captured:

            service.update_product(
                product.id,
                update_request,
            )

    assert failure_triggered is True

    assert type(captured.value) is (
        DatabaseOperationError
    )

    assert captured.value.__cause__ is (
        original_error
    )

    response = captured.value.to_dict()

    assert set(response) == {
        "error_code",
        "message",
    }

    assert response["message"] == (
        "The database operation could not "
        "be completed."
    )

    restored_product = service.get_product(
        product.id
    )

    assert restored_product == original_product

    assert restored_product.description == (
        "Original product description."
    )

    assert service.list_products(
        active_only=False,
    ).total == 1


# ==================================================
# GAP-003
# Strict internal lifecycle status validation
# ==================================================

@pytest.mark.parametrize(
    "invalid_status",
    [
        None,
        0,
        1,
        "true",
        "false",
    ],
)
def test_invalid_internal_lifecycle_status(
    database_blocked_service,
    invalid_status,
):

    with pytest.raises(
        ValidationError,
        match=(
            "Product active status "
            "must be a boolean"
        ),
    ):

        database_blocked_service\
            ._change_product_active_status(
                product_id=uuid4(),
                is_active=invalid_status,
            )
