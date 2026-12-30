
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from pydantic import ValidationError

from backend.schemas.oem_product import (
    OEMProductCreate,
    OEMProductUpdate,
    OEMProductActiveStatus,
    OEMProductResponse,
    OEMProductListResponse,
    OEMProductSummary,
)


pytestmark = pytest.mark.unit


# ==================================================
# Fixtures
# ==================================================


@pytest.fixture
def valid_data():

    return {
        "manufacturer": "Dell Technologies",
        "model_name": "PowerStore 1200T",
        "product_family": "PowerStore",
        "category": "Storage",
        "description": "Enterprise storage platform",
        "official_url": "https://www.dell.com/",
    }


@pytest.fixture
def product_response(valid_data):

    now = datetime.now(timezone.utc)

    return OEMProductResponse(
        id=uuid4(),
        **valid_data,
        is_active=True,
        created_at=now,
        updated_at=now,
    )


# ==================================================
# Product creation
# ==================================================


def test_create_valid_product(valid_data):

    product = OEMProductCreate(
        **valid_data
    )

    assert product.manufacturer == (
        "Dell Technologies"
    )

    assert product.model_name == (
        "PowerStore 1200T"
    )

    assert product.category == "Storage"


def test_create_minimum_required_fields():

    product = OEMProductCreate(
        manufacturer="Dell",
        model_name="PowerStore",
        category="Storage",
    )

    assert product.product_family is None

    assert product.description is None

    assert product.official_url is None


def test_strip_whitespace():

    product = OEMProductCreate(
        manufacturer="  Dell  ",
        model_name="  PowerStore  ",
        category="  Storage  ",
    )

    assert product.manufacturer == "Dell"

    assert product.model_name == "PowerStore"

    assert product.category == "Storage"


def test_normalize_optional_fields():

    product = OEMProductCreate(
        manufacturer="Dell",
        model_name="PowerStore",
        category="Storage",
        product_family="   ",
        description="",
        official_url="   ",
    )

    assert product.product_family is None

    assert product.description is None

    assert product.official_url is None


@pytest.mark.parametrize(
    "field_name",
    [
        "manufacturer",
        "model_name",
        "category",
    ],
)
def test_missing_required_fields(
    valid_data,
    field_name,
):

    valid_data.pop(field_name)

    with pytest.raises(ValidationError):

        OEMProductCreate(
            **valid_data
        )


@pytest.mark.parametrize(
    "field_name",
    [
        "manufacturer",
        "model_name",
        "category",
    ],
)
def test_blank_required_fields(
    valid_data,
    field_name,
):

    valid_data[field_name] = "   "

    with pytest.raises(ValidationError):

        OEMProductCreate(
            **valid_data
        )


@pytest.mark.parametrize(
    "field_name,max_length",
    [
        ("manufacturer", 255),
        ("model_name", 255),
        ("product_family", 255),
        ("category", 100),
        ("description", 10000),
        ("official_url", 2048),
    ],
)
def test_field_length_limits(
    valid_data,
    field_name,
    max_length,
):

    valid_data[field_name] = (
        "a" * (max_length + 1)
    )

    with pytest.raises(ValidationError):

        OEMProductCreate(
            **valid_data
        )


@pytest.mark.parametrize(
    "field_name,value",
    [
        ("id", uuid4()),
        ("is_active", False),
        ("created_at", datetime.now(timezone.utc)),
        ("unknown_field", "unexpected"),
    ],
)
def test_reject_extra_fields(
    valid_data,
    field_name,
    value,
):

    valid_data[field_name] = value

    with pytest.raises(ValidationError):

        OEMProductCreate(
            **valid_data
        )


def test_create_request_is_frozen(valid_data):

    product = OEMProductCreate(
        **valid_data
    )

    with pytest.raises(ValidationError):

        product.manufacturer = "HPE"


# ==================================================
# Official URL validation
# ==================================================


@pytest.mark.parametrize(
    "url",
    [
        "https://www.dell.com/",
        "http://example.com/",
    ],
)
def test_valid_official_urls(
    valid_data,
    url,
):

    valid_data["official_url"] = url

    product = OEMProductCreate(
        **valid_data
    )

    assert product.official_url == url


@pytest.mark.parametrize(
    "url",
    [
        "www.dell.com",
        "not-a-url",
        "ftp://example.com",
        "javascript:alert(1)",
        "https://user:password@example.com",
    ],
)
def test_invalid_official_urls(
    valid_data,
    url,
):

    valid_data["official_url"] = url

    with pytest.raises(ValidationError):

        OEMProductCreate(
            **valid_data
        )


# ==================================================
# Product updates
# ==================================================


def test_partial_product_update():

    update = OEMProductUpdate(
        description="Updated description"
    )

    assert update.model_dump(
        exclude_unset=True
    ) == {
        "description": "Updated description"
    }


def test_clear_optional_field():

    update = OEMProductUpdate(
        description=None
    )

    assert update.model_dump(
        exclude_unset=True
    ) == {
        "description": None
    }


def test_blank_optional_update():

    update = OEMProductUpdate(
        product_family="   "
    )

    assert update.model_dump(
        exclude_unset=True
    ) == {
        "product_family": None
    }


def test_reject_empty_update():

    with pytest.raises(ValidationError):

        OEMProductUpdate()


@pytest.mark.parametrize(
    "field_name",
    [
        "manufacturer",
        "model_name",
        "category",
    ],
)
def test_reject_null_required_update(
    field_name,
):

    with pytest.raises(ValidationError):

        OEMProductUpdate(
            **{field_name: None}
        )


@pytest.mark.parametrize(
    "field_name",
    [
        "manufacturer",
        "model_name",
        "category",
    ],
)
def test_reject_blank_required_update(
    field_name,
):

    with pytest.raises(ValidationError):

        OEMProductUpdate(
            **{field_name: "   "}
        )


def test_reject_activation_in_metadata_update():

    with pytest.raises(ValidationError):

        OEMProductUpdate(
            is_active=False
        )


def test_update_url_validation():

    with pytest.raises(ValidationError):

        OEMProductUpdate(
            official_url="ftp://example.com"
        )


# ==================================================
# Activation status
# ==================================================


@pytest.mark.parametrize(
    "status",
    [True, False],
)
def test_valid_active_status(status):

    request = OEMProductActiveStatus(
        is_active=status
    )

    assert request.is_active is status


@pytest.mark.parametrize(
    "status",
    [
        "true",
        "false",
        1,
        0,
        None,
    ],
)
def test_invalid_active_status(status):

    with pytest.raises(ValidationError):

        OEMProductActiveStatus(
            is_active=status
        )


# ==================================================
# Product response
# ==================================================


def test_response_from_attributes(valid_data):

    now = datetime.now(timezone.utc)

    source = SimpleNamespace(
        id=uuid4(),
        **valid_data,
        is_active=True,
        created_at=now,
        updated_at=now,
    )

    response = OEMProductResponse.model_validate(
        source
    )

    assert response.id == source.id

    assert response.manufacturer == (
        source.manufacturer
    )

    assert response.is_active is True


def test_product_display_name(product_response):

    assert product_response.display_name == (
        "Dell Technologies PowerStore 1200T"
    )


def test_response_is_frozen(product_response):

    with pytest.raises(ValidationError):

        product_response.is_active = False


# ==================================================
# Pagination response
# ==================================================


def test_paginated_response_has_more(
    product_response,
):

    response = OEMProductListResponse(
        items=[product_response],
        total=5,
        offset=0,
        limit=1,
    )

    assert response.has_more is True


def test_paginated_response_last_page(
    product_response,
):

    response = OEMProductListResponse(
        items=[product_response],
        total=5,
        offset=4,
        limit=1,
    )

    assert response.has_more is False


def test_empty_paginated_response():

    response = OEMProductListResponse(
        items=[],
        total=0,
        offset=0,
        limit=100,
    )

    assert response.has_more is False


@pytest.mark.parametrize(
    "field_name,value",
    [
        ("total", -1),
        ("offset", -1),
        ("limit", 0),
        ("limit", 1001),
    ],
)
def test_invalid_pagination_response(
    field_name,
    value,
):

    data = {
        "items": [],
        "total": 0,
        "offset": 0,
        "limit": 100,
    }

    data[field_name] = value

    with pytest.raises(ValidationError):

        OEMProductListResponse(
            **data
        )


# ==================================================
# Catalogue summary
# ==================================================


def test_empty_product_summary():

    summary = OEMProductSummary()

    assert summary.total == 0

    assert summary.active_percentage == 0.0


def test_product_summary_calculations():

    summary = OEMProductSummary(
        active=24,
        inactive=6,
        manufacturers=5,
        categories=4,
    )

    assert summary.total == 30

    assert summary.active_percentage == 80.0


@pytest.mark.parametrize(
    "field_name",
    [
        "active",
        "inactive",
        "manufacturers",
        "categories",
    ],
)
def test_negative_summary_counts(
    field_name,
):

    with pytest.raises(ValidationError):

        OEMProductSummary(
            **{field_name: -1}
        )
