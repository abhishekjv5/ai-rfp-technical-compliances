
from uuid import uuid4

import pytest

from backend.core.exceptions import (
    ValidationError,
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
# Invalid input constants
# ==================================================

INVALID_UUIDS = [
    None,
    "",
    "invalid-uuid",
    str(uuid4()),
    123,
    True,
    [],
]


INVALID_OFFSETS = [
    -1,
    -100,
    "10",
    1.5,
    True,
    None,
]


INVALID_LIMITS = [
    -1,
    0,
    1001,
    "10",
    1.5,
    True,
    None,
]


INVALID_BOOLEAN_VALUES = [
    None,
    0,
    1,
    "true",
    "false",
]


INVALID_TEXT_VALUES = [
    None,
    "",
    " ",
    "\t\n",
    123,
    True,
    [],
]


# ==================================================
# Service fixture
# ==================================================

@pytest.fixture
def service(test_session_factory):

    return OEMProductService(
        session_factory=test_session_factory,
    )


# ==================================================
# Valid request fixtures
# ==================================================

@pytest.fixture
def valid_create_request():

    return OEMProductCreate(
        manufacturer="Dell Technologies",
        model_name="PowerStore 1200T",
        category="Storage",
    )


@pytest.fixture
def valid_update_request():

    return OEMProductUpdate(
        description="Updated description",
    )



# ==================================================
# Invalid UUID validation tests
# ==================================================

@pytest.mark.parametrize(
    "product_id",
    INVALID_UUIDS,
)
def test_get_product_invalid_uuid(
    service,
    product_id,
):

    with pytest.raises(ValidationError):

        service.get_product(
            product_id
        )


@pytest.mark.parametrize(
    "product_id",
    INVALID_UUIDS,
)
def test_update_product_invalid_uuid(
    service,
    product_id,
    valid_update_request,
):

    with pytest.raises(ValidationError):

        service.update_product(
            product_id=product_id,
            request=valid_update_request,
        )


@pytest.mark.parametrize(
    "product_id",
    INVALID_UUIDS,
)
def test_activate_product_invalid_uuid(
    service,
    product_id,
):

    with pytest.raises(ValidationError):

        service.activate_product(
            product_id
        )


@pytest.mark.parametrize(
    "product_id",
    INVALID_UUIDS,
)
def test_deactivate_product_invalid_uuid(
    service,
    product_id,
):

    with pytest.raises(ValidationError):

        service.deactivate_product(
            product_id
        )



# ==================================================
# Incorrect request object validation tests
# ==================================================

@pytest.mark.parametrize(
    "request_value",
    [
        None,
        {},
        {
            "manufacturer": "Dell Technologies",
            "model_name": "PowerStore 1200T",
            "category": "Storage",
        },
        "invalid-request",
        OEMProductUpdate(
            description="Incorrect request schema",
        ),
    ],
)
def test_create_product_invalid_request(
    service,
    request_value,
):

    with pytest.raises(ValidationError):

        service.create_product(
            request_value
        )


@pytest.mark.parametrize(
    "request_value",
    [
        None,
        {},
        {
            "description": "Updated description",
        },
        "invalid-request",
        OEMProductCreate(
            manufacturer="Dell Technologies",
            model_name="PowerStore 1200T",
            category="Storage",
        ),
    ],
)
def test_update_product_invalid_request(
    service,
    valid_create_request,
    request_value,
):

    product = service.create_product(
        valid_create_request
    )

    with pytest.raises(ValidationError):

        service.update_product(
            product_id=product.id,
            request=request_value,
        )

    retrieved = service.get_product(
        product.id
    )

    assert retrieved.model_dump() == (
        product.model_dump()
    )



# ==================================================
# Paginated service method dispatcher
# ==================================================

PAGINATED_METHODS = [
    "list_products",
    "search_products",
    "get_products_by_manufacturer",
    "get_products_by_category",
]


def call_paginated_method(
    service,
    method_name,
    **kwargs,
):

    if method_name == "list_products":

        return service.list_products(
            **kwargs,
        )

    if method_name == "search_products":

        return service.search_products(
            keyword="PowerStore",
            **kwargs,
        )

    if method_name == "get_products_by_manufacturer":

        return service.get_products_by_manufacturer(
            manufacturer="Dell Technologies",
            **kwargs,
        )

    if method_name == "get_products_by_category":

        return service.get_products_by_category(
            category="Storage",
            **kwargs,
        )

    raise AssertionError(
        f"Unknown test method: {method_name}"
    )


# ==================================================
# Invalid pagination offset tests
# ==================================================

@pytest.mark.parametrize(
    "method_name",
    PAGINATED_METHODS,
)
@pytest.mark.parametrize(
    "offset",
    INVALID_OFFSETS,
)
def test_invalid_pagination_offset(
    service,
    method_name,
    offset,
):

    with pytest.raises(ValidationError):

        call_paginated_method(
            service,
            method_name,
            offset=offset,
        )



# ==================================================
# Invalid pagination limit tests
# ==================================================

@pytest.mark.parametrize(
    "method_name",
    PAGINATED_METHODS,
)
@pytest.mark.parametrize(
    "limit",
    INVALID_LIMITS,
)
def test_invalid_pagination_limit(
    service,
    method_name,
    limit,
):

    with pytest.raises(ValidationError):

        call_paginated_method(
            service,
            method_name,
            limit=limit,
        )



# ==================================================
# Active-only filter validation tests
# ==================================================

ACTIVE_FILTER_METHODS = [
    *PAGINATED_METHODS,
    "get_manufacturers",
    "get_categories",
]


@pytest.mark.parametrize(
    "method_name",
    ACTIVE_FILTER_METHODS,
)
@pytest.mark.parametrize(
    "active_only",
    INVALID_BOOLEAN_VALUES,
)
def test_invalid_active_only_filter(
    service,
    method_name,
    active_only,
):

    with pytest.raises(ValidationError):

        if method_name in PAGINATED_METHODS:

            call_paginated_method(
                service,
                method_name,
                active_only=active_only,
            )

        else:

            method = getattr(
                service,
                method_name,
            )

            method(
                active_only=active_only,
            )



# ==================================================
# Search and filter text validation tests
# ==================================================

@pytest.mark.parametrize(
    "keyword",
    INVALID_TEXT_VALUES,
)
def test_invalid_search_keyword(
    service,
    keyword,
):

    with pytest.raises(ValidationError):

        service.search_products(
            keyword=keyword,
        )


@pytest.mark.parametrize(
    "manufacturer",
    INVALID_TEXT_VALUES,
)
def test_invalid_manufacturer_filter(
    service,
    manufacturer,
):

    with pytest.raises(ValidationError):

        service.get_products_by_manufacturer(
            manufacturer=manufacturer,
        )


@pytest.mark.parametrize(
    "category",
    INVALID_TEXT_VALUES,
)
def test_invalid_category_filter(
    service,
    category,
):

    with pytest.raises(ValidationError):

        service.get_products_by_category(
            category=category,
        )



# ==================================================
# Valid pagination boundary tests
# ==================================================

@pytest.mark.parametrize(
    "method_name",
    PAGINATED_METHODS,
)
@pytest.mark.parametrize(
    "limit",
    [1, 1000],
)
def test_valid_pagination_boundaries(
    service,
    valid_create_request,
    method_name,
    limit,
):

    product = service.create_product(
        valid_create_request
    )

    result = call_paginated_method(
        service,
        method_name,
        offset=0,
        limit=limit,
        active_only=True,
    )

    assert result.total == 1

    assert len(result.items) == 1

    assert result.items[0].id == (
        product.id
    )

    assert result.offset == 0

    assert result.limit == limit

    assert result.has_more is False



# ==================================================
# Validation before database access tests
# ==================================================

@pytest.fixture
def database_blocked_service():

    def forbidden_session_factory():

        pytest.fail(
            "Database session was opened "
            "before input validation completed."
        )

    return OEMProductService(
        session_factory=forbidden_session_factory,
    )


def test_invalid_uuid_rejected_before_database(
    database_blocked_service,
):

    with pytest.raises(ValidationError):

        database_blocked_service.get_product(
            "invalid-uuid"
        )


def test_invalid_request_rejected_before_database(
    database_blocked_service,
):

    with pytest.raises(ValidationError):

        database_blocked_service.create_product(
            {}
        )


def test_invalid_pagination_rejected_before_database(
    database_blocked_service,
):

    with pytest.raises(ValidationError):

        database_blocked_service.list_products(
            offset=-1,
            limit=100,
        )


def test_invalid_search_rejected_before_database(
    database_blocked_service,
):

    with pytest.raises(ValidationError):

        database_blocked_service.search_products(
            keyword="   ",
        )
