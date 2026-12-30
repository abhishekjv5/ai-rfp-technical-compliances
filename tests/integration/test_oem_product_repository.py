
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import OEMProduct
from backend.repositories import OEMProductRepository


pytestmark = pytest.mark.integration


@pytest.fixture
def oem_repository(
    db_session: Session,
) -> OEMProductRepository:

    return OEMProductRepository(db_session)


def create_oem_product(
    manufacturer="Test Storage Systems",
    model_name=None,
    category="Enterprise Storage",
    is_active=True,
):

    if model_name is None:
        model_name = f"Storage-{uuid4().hex[:12]}"

    return OEMProduct(
        manufacturer=manufacturer,
        model_name=model_name,
        product_family="Enterprise Storage Series",
        category=category,
        description=(
            "Enterprise all-flash storage system "
            "with dual controllers and 25 GbE connectivity"
        ),
        official_url="https://example.com/products/storage",
        is_active=is_active,
    )


@pytest.fixture
def sample_product(oem_repository):

    return oem_repository.add(
        create_oem_product()
    )


def test_create_oem_product(sample_product):

    assert sample_product.id is not None

    assert sample_product.manufacturer == (
        "Test Storage Systems"
    )

    assert sample_product.category == (
        "Enterprise Storage"
    )

    assert sample_product.created_at is not None


def test_default_active_status(oem_repository):

    product = OEMProduct(
        manufacturer="Default Test Manufacturer",
        model_name=f"Model-{uuid4().hex[:12]}",
        category="Enterprise Storage",
    )

    product = oem_repository.add(product)

    assert product.is_active is True


def test_get_product_by_id(
    oem_repository,
    sample_product,
):

    product = oem_repository.get_by_id(
        sample_product.id
    )

    assert product is not None
    assert product.id == sample_product.id


def test_get_nonexistent_product(oem_repository):

    assert oem_repository.get_by_id(uuid4()) is None


def test_get_products_by_manufacturer(
    oem_repository,
    sample_product,
):

    products = oem_repository.get_by_manufacturer(
        "test storage systems"
    )

    assert sample_product.id in {
        product.id for product in products
    }

    assert all(
        product.manufacturer.lower()
        == "test storage systems"
        for product in products
    )


def test_get_products_by_category(
    oem_repository,
    sample_product,
):

    products = oem_repository.get_by_category(
        "enterprise storage"
    )

    assert sample_product.id in {
        product.id for product in products
    }


def test_get_product_by_manufacturer_and_model(
    oem_repository,
    sample_product,
):

    product = (
        oem_repository.get_by_manufacturer_and_model(
            sample_product.manufacturer,
            sample_product.model_name,
        )
    )

    assert product is not None
    assert product.id == sample_product.id


def test_duplicate_product_rejected(
    db_session,
    oem_repository,
    sample_product,
):

    duplicate = create_oem_product(
        manufacturer=sample_product.manufacturer,
        model_name=sample_product.model_name,
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            oem_repository.add(duplicate)

    original = (
        oem_repository.get_by_manufacturer_and_model(
            sample_product.manufacturer,
            sample_product.model_name,
        )
    )

    assert original is not None
    assert original.id == sample_product.id


def test_same_model_different_manufacturers(
    oem_repository,
    sample_product,
):

    second_product = oem_repository.add(
        create_oem_product(
            manufacturer="Independent Manufacturer",
            model_name=sample_product.model_name,
        )
    )

    assert second_product.id != sample_product.id

    assert (
        second_product.model_name
        == sample_product.model_name
    )


def test_get_active_products(
    oem_repository,
    sample_product,
):

    inactive_product = oem_repository.add(
        create_oem_product(is_active=False)
    )

    products = oem_repository.get_active_products()

    product_ids = {
        product.id for product in products
    }

    assert sample_product.id in product_ids
    assert inactive_product.id not in product_ids

    assert all(
        product.is_active for product in products
    )


def test_manufacturer_filter_excludes_inactive(
    oem_repository,
    sample_product,
):

    inactive_product = oem_repository.add(
        create_oem_product(is_active=False)
    )

    products = oem_repository.get_by_manufacturer(
        sample_product.manufacturer
    )

    product_ids = {
        product.id for product in products
    }

    assert sample_product.id in product_ids
    assert inactive_product.id not in product_ids


def test_include_inactive_products(
    oem_repository,
    sample_product,
):

    inactive_product = oem_repository.add(
        create_oem_product(is_active=False)
    )

    products = oem_repository.get_by_manufacturer(
        sample_product.manufacturer,
        active_only=False,
    )

    product_ids = {
        product.id for product in products
    }

    assert sample_product.id in product_ids
    assert inactive_product.id in product_ids


def test_get_distinct_manufacturers(
    oem_repository,
    sample_product,
):

    oem_repository.add(
        create_oem_product(
            manufacturer=sample_product.manufacturer
        )
    )

    manufacturers = oem_repository.get_manufacturers()

    assert sample_product.manufacturer in manufacturers

    assert manufacturers.count(
        sample_product.manufacturer
    ) == 1


def test_get_distinct_categories(
    oem_repository,
    sample_product,
):

    oem_repository.add(
        create_oem_product(
            category=sample_product.category
        )
    )

    categories = oem_repository.get_categories()

    assert sample_product.category in categories

    assert categories.count(
        sample_product.category
    ) == 1


def test_search_by_model(
    oem_repository,
    sample_product,
):

    products = oem_repository.search(
        sample_product.model_name
    )

    assert sample_product.id in {
        product.id for product in products
    }


def test_search_by_description(
    oem_repository,
    sample_product,
):

    products = oem_repository.search(
        "25 GbE connectivity"
    )

    assert sample_product.id in {
        product.id for product in products
    }


def test_search_excludes_inactive(
    oem_repository,
):

    product = oem_repository.add(
        create_oem_product(is_active=False)
    )

    products = oem_repository.search(
        product.model_name
    )

    assert product.id not in {
        item.id for item in products
    }


def test_search_includes_inactive_when_requested(
    oem_repository,
):

    product = oem_repository.add(
        create_oem_product(is_active=False)
    )

    products = oem_repository.search(
        product.model_name,
        active_only=False,
    )

    assert product.id in {
        item.id for item in products
    }


def test_empty_search_rejected(oem_repository):

    with pytest.raises(ValueError):
        oem_repository.search("   ")


def test_deactivate_product(
    oem_repository,
    sample_product,
):

    product = oem_repository.set_active_status(
        sample_product.id,
        False,
    )

    assert product is not None
    assert product.is_active is False

    products = oem_repository.get_active_products()

    assert sample_product.id not in {
        item.id for item in products
    }


def test_reactivate_product(
    oem_repository,
    sample_product,
):

    oem_repository.set_active_status(
        sample_product.id,
        False,
    )

    product = oem_repository.set_active_status(
        sample_product.id,
        True,
    )

    assert product is not None
    assert product.is_active is True


def test_update_nonexistent_product(oem_repository):

    result = oem_repository.set_active_status(
        uuid4(),
        False,
    )

    assert result is None


def test_count_products(oem_repository):

    initial_count = oem_repository.count()

    oem_repository.add(
        create_oem_product()
    )

    assert oem_repository.count() == initial_count + 1


def test_product_pagination(oem_repository):

    manufacturer = f"Manufacturer-{uuid4().hex[:12]}"

    for index in range(3):

        oem_repository.add(
            create_oem_product(
                manufacturer=manufacturer,
                model_name=f"Model-{index}",
            )
        )

    first_page = oem_repository.get_by_manufacturer(
        manufacturer,
        offset=0,
        limit=2,
    )

    second_page = oem_repository.get_by_manufacturer(
        manufacturer,
        offset=2,
        limit=2,
    )

    assert len(first_page) == 2
    assert len(second_page) == 1

    assert {
        product.id for product in first_page
    }.isdisjoint({
        product.id for product in second_page
    })


def test_invalid_pagination(oem_repository):

    with pytest.raises(ValueError):

        oem_repository.get_active_products(
            offset=-1,
            limit=10,
        )
