
from uuid import uuid4

import pytest

from backend.models.oem_product import OEMProduct
from backend.repositories.oem_product_repository import (
    OEMProductRepository,
)


pytestmark = pytest.mark.integration


# ==================================================
# Fixtures
# ==================================================

@pytest.fixture
def repository(db_session):
    return OEMProductRepository(db_session)


@pytest.fixture
def sample_products(repository):

    products = {
        "dell_storage_1": OEMProduct(
            manufacturer="Dell Technologies",
            model_name="PowerStore 1200T",
            category="Storage",
            product_family="PowerStore",
            description="Enterprise storage system",
            is_active=True,
        ),

        "dell_storage_2": OEMProduct(
            manufacturer="DELL TECHNOLOGIES",
            model_name="PowerStore 3200T",
            category="STORAGE",
            product_family="PowerStore",
            description="Enterprise storage system",
            is_active=True,
        ),

        "dell_server": OEMProduct(
            manufacturer="Dell Technologies",
            model_name="PowerEdge R760",
            category="Server",
            product_family="PowerEdge",
            is_active=False,
        ),

        "hpe_server": OEMProduct(
            manufacturer="HPE",
            model_name="ProLiant DL380",
            category="Server",
            product_family="ProLiant",
            is_active=True,
        ),

        "cisco_network": OEMProduct(
            manufacturer="Cisco",
            model_name="Nexus 9300",
            category="Networking",
            product_family="Nexus",
            is_active=False,
        ),
    }

    for product in products.values():
        repository.add(product)

    return products


# ==================================================
# 1. Product locking
# ==================================================

def test_get_for_update_existing_product(
    repository,
    sample_products,
):
    product = sample_products["dell_storage_1"]

    result = repository.get_for_update(product.id)

    assert result is not None
    assert result.id == product.id
    assert result.model_name == "PowerStore 1200T"


def test_get_for_update_nonexistent_product(
    repository,
):
    result = repository.get_for_update(uuid4())

    assert result is None


# ==================================================
# 2. Case-insensitive identity lookup
# ==================================================

def test_get_by_identity_exact_match(
    repository,
    sample_products,
):
    result = repository.get_by_identity(
        "Dell Technologies",
        "PowerStore 1200T",
    )

    assert result is not None
    assert result.id == (
        sample_products["dell_storage_1"].id
    )


def test_get_by_identity_case_insensitive(
    repository,
    sample_products,
):
    result = repository.get_by_identity(
        "dell technologies",
        "POWERSTORE 1200T",
    )

    assert result is not None
    assert result.id == (
        sample_products["dell_storage_1"].id
    )

    assert result.manufacturer == "Dell Technologies"
    assert result.model_name == "PowerStore 1200T"


def test_get_by_identity_inactive_product(
    repository,
    sample_products,
):
    result = repository.get_by_identity(
        "DELL TECHNOLOGIES",
        "poweredge r760",
    )

    assert result is not None
    assert result.id == (
        sample_products["dell_server"].id
    )
    assert result.is_active is False


def test_get_by_identity_nonexistent_product(
    repository,
    sample_products,
):
    result = repository.get_by_identity(
        "Unknown Manufacturer",
        "Unknown Model",
    )

    assert result is None


# ==================================================
# 3. Product listing and pagination
# ==================================================

def test_list_products_active_only(
    repository,
    sample_products,
):
    results = repository.list_products()

    assert len(results) == 3
    assert all(
        product.is_active for product in results
    )


def test_list_products_include_inactive(
    repository,
    sample_products,
):
    results = repository.list_products(
        active_only=False,
    )

    assert len(results) == 5

    assert sum(
        not product.is_active for product in results
    ) == 2


def test_list_products_pagination(
    repository,
    sample_products,
):
    first_page = repository.list_products(
        offset=0,
        limit=2,
        active_only=False,
    )

    second_page = repository.list_products(
        offset=2,
        limit=2,
        active_only=False,
    )

    third_page = repository.list_products(
        offset=4,
        limit=2,
        active_only=False,
    )

    assert len(first_page) == 2
    assert len(second_page) == 2
    assert len(third_page) == 1

    combined_ids = {
        product.id
        for product in (
            first_page + second_page + third_page
        )
    }

    assert len(combined_ids) == 5


def test_list_products_invalid_offset(
    repository,
):
    with pytest.raises(ValueError):
        repository.list_products(offset=-1)


def test_list_products_invalid_limit(
    repository,
):
    for invalid_limit in (0, -1, 1001):
        with pytest.raises(ValueError):
            repository.list_products(
                limit=invalid_limit,
            )


# ==================================================
# 4. Product counting
# ==================================================

def test_count_active_products(
    repository,
    sample_products,
):
    assert repository.count_products() == 3


def test_count_all_products(
    repository,
    sample_products,
):
    assert repository.count_products(
        active_only=False,
    ) == 5


def test_count_products_empty_catalogue(
    repository,
):
    assert repository.count_products() == 0

    assert repository.count_products(
        active_only=False,
    ) == 0


# ==================================================
# 5. Manufacturer counting
# ==================================================

def test_count_by_manufacturer_active_only(
    repository,
    sample_products,
):
    result = repository.count_by_manufacturer(
        "Dell Technologies",
    )

    assert result == 2


def test_count_by_manufacturer_case_insensitive(
    repository,
    sample_products,
):
    result = repository.count_by_manufacturer(
        "  dell technologies  ",
        active_only=False,
    )

    assert result == 3


def test_count_by_manufacturer_nonexistent(
    repository,
    sample_products,
):
    result = repository.count_by_manufacturer(
        "Unknown Manufacturer",
    )

    assert result == 0


# ==================================================
# 6. Category counting
# ==================================================

def test_count_by_category_active_only(
    repository,
    sample_products,
):
    result = repository.count_by_category(
        "Server",
    )

    assert result == 1


def test_count_by_category_case_insensitive(
    repository,
    sample_products,
):
    assert repository.count_by_category(
        "  storage  ",
    ) == 2

    assert repository.count_by_category(
        "SERVER",
        active_only=False,
    ) == 2


def test_count_by_category_nonexistent(
    repository,
    sample_products,
):
    result = repository.count_by_category(
        "Unknown Category",
    )

    assert result == 0


# ==================================================
# 7. Search result counting
# ==================================================

def test_count_search_results_active_only(
    repository,
    sample_products,
):
    result = repository.count_search_results(
        "dell",
    )

    assert result == 2


def test_count_search_results_include_inactive(
    repository,
    sample_products,
):
    result = repository.count_search_results(
        "DELL",
        active_only=False,
    )

    assert result == 3


def test_count_search_results_matches_search(
    repository,
    sample_products,
):
    for keyword in (
        "dell",
        "storage",
        "PowerStore",
        "server",
        "Enterprise",
        "Nexus",
        "unknown",
    ):
        for active_only in (True, False):

            results = repository.search(
                keyword=keyword,
                active_only=active_only,
            )

            count = repository.count_search_results(
                keyword=keyword,
                active_only=active_only,
            )

            assert count == len(results)


def test_count_search_results_literal_wildcards(
    repository,
    sample_products,
):
    repository.add(
        OEMProduct(
            manufacturer="Test Manufacturer",
            model_name="Capacity_100%",
            category="Storage",
            is_active=True,
        )
    )

    repository.add(
        OEMProduct(
            manufacturer="Test Manufacturer",
            model_name="CapacityX100",
            category="Storage",
            is_active=True,
        )
    )

    assert repository.count_search_results(
        "100%",
    ) == 1

    assert repository.count_search_results(
        "Capacity_",
    ) == 1


def test_count_search_results_empty_keyword(
    repository,
):
    for keyword in ("", " ", "   "):
        with pytest.raises(ValueError):
            repository.count_search_results(keyword)


# ==================================================
# 8. Product catalogue summary
# ==================================================

def test_get_product_summary_empty_catalogue(
    repository,
):
    result = repository.get_product_summary()

    assert result == {
        "active": 0,
        "inactive": 0,
        "manufacturers": 0,
        "categories": 0,
    }


def test_get_product_summary_populated_catalogue(
    repository,
    sample_products,
):
    result = repository.get_product_summary()

    assert result == {
        "active": 3,
        "inactive": 2,
        "manufacturers": 3,
        "categories": 3,
    }


def test_get_product_summary_after_deactivation(
    repository,
    sample_products,
):
    product = sample_products["dell_storage_1"]

    repository.set_active_status(
        product_id=product.id,
        is_active=False,
    )

    result = repository.get_product_summary()

    assert result == {
        "active": 2,
        "inactive": 3,
        "manufacturers": 3,
        "categories": 3,
    }





# ==================================================
# 9. Manufacturer and category normalization
# ==================================================

def test_manufacturer_case_normalization(
    repository,
    sample_products,
):
    manufacturers = repository.get_manufacturers(
        active_only=False,
    )

    normalized = [
        value.lower()
        for value in manufacturers
    ]

    assert len(manufacturers) == 3

    assert normalized.count(
        "dell technologies"
    ) == 1

    assert set(normalized) == {
        "dell technologies",
        "hpe",
        "cisco",
    }


def test_category_case_normalization(
    repository,
    sample_products,
):
    categories = repository.get_categories(
        active_only=False,
    )

    normalized = [
        value.lower()
        for value in categories
    ]

    assert len(categories) == 3

    assert normalized.count("storage") == 1

    assert set(normalized) == {
        "storage",
        "server",
        "networking",
    }


def test_normalized_manufacturers_active_only(
    repository,
    sample_products,
):
    manufacturers = repository.get_manufacturers(
        active_only=True,
    )

    normalized = {
        value.lower()
        for value in manufacturers
    }

    assert len(manufacturers) == 2

    assert normalized == {
        "dell technologies",
        "hpe",
    }

    assert "cisco" not in normalized


def test_normalized_categories_active_only(
    repository,
    sample_products,
):
    categories = repository.get_categories(
        active_only=True,
    )

    normalized = {
        value.lower()
        for value in categories
    }

    assert len(categories) == 2

    assert normalized == {
        "storage",
        "server",
    }

    assert "networking" not in normalized


def test_normalized_manufacturer_ordering(
    repository,
    sample_products,
):
    manufacturers = repository.get_manufacturers(
        active_only=False,
    )

    normalized = [
        value.lower()
        for value in manufacturers
    ]

    assert normalized == [
        "cisco",
        "dell technologies",
        "hpe",
    ]


def test_normalized_category_ordering(
    repository,
    sample_products,
):
    categories = repository.get_categories(
        active_only=False,
    )

    normalized = [
        value.lower()
        for value in categories
    ]

    assert normalized == [
        "networking",
        "server",
        "storage",
    ]


def test_normalized_lists_match_summary(
    repository,
    sample_products,
):
    summary = repository.get_product_summary()

    manufacturers = repository.get_manufacturers(
        active_only=False,
    )

    categories = repository.get_categories(
        active_only=False,
    )

    assert len(manufacturers) == (
        summary["manufacturers"]
    )

    assert len(categories) == (
        summary["categories"]
    )


def test_normalization_preserves_original_values(
    db_session,
    repository,
    sample_products,
):
    first = sample_products["dell_storage_1"]
    second = sample_products["dell_storage_2"]

    manufacturers = repository.get_manufacturers(
        active_only=False,
    )

    categories = repository.get_categories(
        active_only=False,
    )

    assert any(
        value in {
            "Dell Technologies",
            "DELL TECHNOLOGIES",
        }
        for value in manufacturers
    )

    assert any(
        value in {"Storage", "STORAGE"}
        for value in categories
    )

    db_session.refresh(first)
    db_session.refresh(second)

    assert first.manufacturer == "Dell Technologies"
    assert second.manufacturer == "DELL TECHNOLOGIES"

    assert first.category == "Storage"
    assert second.category == "STORAGE"
