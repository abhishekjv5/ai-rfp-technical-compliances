
from uuid import UUID, uuid4

import pytest

from backend.core.exceptions import (
    DuplicateResourceError,
    ResourceNotFoundError,
    ValidationError,
)

from backend.schemas.oem_product import (
    OEMProductCreate,
    OEMProductUpdate,
    OEMProductResponse,
)

from backend.services.oem_product_service import (
    OEMProductService,
)


pytestmark = pytest.mark.integration


# ==================================================
# Test fixtures
# ==================================================

@pytest.fixture
def service(test_session_factory):

    return OEMProductService(
        session_factory=test_session_factory,
    )


@pytest.fixture
def product_factory(service):

    def create(
        manufacturer="Dell Technologies",
        model_name="PowerStore 1200T",
        category="Storage",
        **kwargs,
    ):

        request = OEMProductCreate(
            manufacturer=manufacturer,
            model_name=model_name,
            category=category,
            **kwargs,
        )

        return service.create_product(request)

    return create


# ==================================================
# Product registration tests
# ==================================================

def test_create_product_required_fields(
    product_factory,
):

    product = product_factory()

    assert isinstance(product, OEMProductResponse)
    assert isinstance(product.id, UUID)

    assert product.manufacturer == "Dell Technologies"
    assert product.model_name == "PowerStore 1200T"
    assert product.category == "Storage"

    assert product.product_family is None
    assert product.description is None
    assert product.official_url is None

    assert product.is_active is True

    assert product.created_at is not None
    assert product.updated_at is not None


def test_create_product_all_fields(
    product_factory,
):

    product = product_factory(
        product_family="PowerStore",
        description="Enterprise storage system",
        official_url="https://www.dell.com/",
    )

    assert product.product_family == "PowerStore"

    assert product.description == (
        "Enterprise storage system"
    )

    assert product.official_url == (
        "https://www.dell.com/"
    )

    assert product.is_active is True


def test_create_product_normalizes_whitespace(
    product_factory,
):

    product = product_factory(
        manufacturer="  Dell Technologies  ",
        model_name="  PowerStore 1200T  ",
        category="  Storage  ",
        product_family="  PowerStore  ",
        description="  Enterprise storage  ",
    )

    assert product.manufacturer == "Dell Technologies"
    assert product.model_name == "PowerStore 1200T"
    assert product.category == "Storage"
    assert product.product_family == "PowerStore"
    assert product.description == "Enterprise storage"


def test_create_exact_duplicate_rejected(
    service,
    product_factory,
):

    original = product_factory()

    with pytest.raises(DuplicateResourceError):

        product_factory()

    assert service.list_products().total == 1

    retrieved = service.get_product(original.id)

    assert retrieved.id == original.id


def test_create_case_insensitive_duplicate_rejected(
    service,
    product_factory,
):

    product_factory()

    with pytest.raises(DuplicateResourceError):

        product_factory(
            manufacturer="DELL TECHNOLOGIES",
            model_name="POWERSTORE 1200T",
        )

    assert service.list_products().total == 1


def test_same_manufacturer_different_model_allowed(
    service,
    product_factory,
):

    first = product_factory()

    second = product_factory(
        model_name="PowerStore 3200T",
    )

    assert first.id != second.id

    assert first.manufacturer == second.manufacturer

    assert first.model_name != second.model_name

    assert service.list_products().total == 2


def test_different_manufacturer_same_model_allowed(
    service,
    product_factory,
):

    first = product_factory(
        manufacturer="Manufacturer A",
        model_name="Model X",
    )

    second = product_factory(
        manufacturer="Manufacturer B",
        model_name="Model X",
    )

    assert first.id != second.id

    assert first.model_name == second.model_name

    assert first.manufacturer != second.manufacturer

    assert service.list_products().total == 2


def test_create_duplicate_inactive_product_rejected(
    service,
    product_factory,
):

    original = product_factory()

    service.deactivate_product(original.id)

    with pytest.raises(DuplicateResourceError):

        product_factory(
            manufacturer="dell technologies",
            model_name="powerstore 1200t",
        )

    assert service.list_products().total == 0

    assert service.list_products(
        active_only=False,
    ).total == 1


# ==================================================
# Product retrieval tests
# ==================================================

def test_get_existing_product(
    service,
    product_factory,
):

    original = product_factory()

    retrieved = service.get_product(original.id)

    assert retrieved.id == original.id

    assert retrieved.manufacturer == (
        original.manufacturer
    )

    assert retrieved.model_name == original.model_name

    assert retrieved.category == original.category

    assert retrieved.is_active is True


def test_get_nonexistent_product(
    service,
):

    with pytest.raises(ResourceNotFoundError):

        service.get_product(uuid4())


def test_get_inactive_product(
    service,
    product_factory,
):

    original = product_factory()

    service.deactivate_product(original.id)

    retrieved = service.get_product(original.id)

    assert retrieved.id == original.id

    assert retrieved.is_active is False


def test_get_product_using_new_service_instance(
    service,
    product_factory,
    test_session_factory,
):

    original = product_factory()

    another_service = OEMProductService(
        session_factory=test_session_factory,
    )

    retrieved = another_service.get_product(
        original.id
    )

    assert retrieved.id == original.id

    assert retrieved.model_dump() == (
        original.model_dump()
    )



# ==================================================
# Product update tests
# ==================================================

def test_update_product_description_only(
    service,
    product_factory,
):

    original = product_factory(
        product_family="PowerStore",
        official_url="https://www.dell.com/",
    )

    updated = service.update_product(
        product_id=original.id,
        request=OEMProductUpdate(
            description="Updated storage description",
        ),
    )

    assert updated.id == original.id

    assert updated.description == (
        "Updated storage description"
    )

    assert updated.manufacturer == original.manufacturer

    assert updated.model_name == original.model_name

    assert updated.category == original.category

    assert updated.product_family == (
        original.product_family
    )

    assert updated.official_url == original.official_url

    assert updated.is_active == original.is_active

    assert updated.created_at == original.created_at


def test_update_multiple_product_fields(
    service,
    product_factory,
):

    original = product_factory()

    updated = service.update_product(
        product_id=original.id,
        request=OEMProductUpdate(
            category="Enterprise Storage",
            product_family="PowerStore",
            description="Updated technical description",
            official_url="https://www.dell.com/",
        ),
    )

    assert updated.category == "Enterprise Storage"

    assert updated.product_family == "PowerStore"

    assert updated.description == (
        "Updated technical description"
    )

    assert updated.official_url == (
        "https://www.dell.com/"
    )


def test_update_clear_optional_fields(
    service,
    product_factory,
):

    original = product_factory(
        product_family="PowerStore",
        description="Enterprise storage",
        official_url="https://www.dell.com/",
    )

    updated = service.update_product(
        product_id=original.id,
        request=OEMProductUpdate(
            product_family=None,
            description=None,
            official_url=None,
        ),
    )

    assert updated.product_family is None

    assert updated.description is None

    assert updated.official_url is None

    assert updated.manufacturer == original.manufacturer

    assert updated.model_name == original.model_name


def test_update_product_manufacturer(
    service,
    product_factory,
):

    original = product_factory(
        manufacturer="Dell",
    )

    updated = service.update_product(
        product_id=original.id,
        request=OEMProductUpdate(
            manufacturer="Dell Technologies",
        ),
    )

    assert updated.id == original.id

    assert updated.manufacturer == "Dell Technologies"

    assert updated.model_name == original.model_name


def test_update_product_model_name(
    service,
    product_factory,
):

    original = product_factory(
        model_name="PowerStore 1200",
    )

    updated = service.update_product(
        product_id=original.id,
        request=OEMProductUpdate(
            model_name="PowerStore 1200T",
        ),
    )

    assert updated.id == original.id

    assert updated.model_name == "PowerStore 1200T"


def test_update_identity_capitalization_allowed(
    service,
    product_factory,
):

    original = product_factory()

    updated = service.update_product(
        product_id=original.id,
        request=OEMProductUpdate(
            manufacturer="DELL TECHNOLOGIES",
            model_name="POWERSTORE 1200T",
        ),
    )

    assert updated.id == original.id

    assert updated.manufacturer == "DELL TECHNOLOGIES"

    assert updated.model_name == "POWERSTORE 1200T"

    assert service.list_products().total == 1


def test_update_to_existing_identity_rejected(
    service,
    product_factory,
):

    first = product_factory()

    second = product_factory(
        model_name="PowerStore 3200T",
    )

    with pytest.raises(DuplicateResourceError):

        service.update_product(
            product_id=second.id,
            request=OEMProductUpdate(
                manufacturer=first.manufacturer,
                model_name=first.model_name,
            ),
        )

    assert service.list_products().total == 2


def test_update_to_case_insensitive_duplicate_rejected(
    service,
    product_factory,
):

    product_factory()

    second = product_factory(
        model_name="PowerStore 3200T",
    )

    with pytest.raises(DuplicateResourceError):

        service.update_product(
            product_id=second.id,
            request=OEMProductUpdate(
                manufacturer="dell technologies",
                model_name="POWERSTORE 1200T",
            ),
        )

    assert service.list_products().total == 2


def test_update_to_inactive_product_identity_rejected(
    service,
    product_factory,
):

    first = product_factory()

    second = product_factory(
        model_name="PowerStore 3200T",
    )

    service.deactivate_product(first.id)

    with pytest.raises(DuplicateResourceError):

        service.update_product(
            product_id=second.id,
            request=OEMProductUpdate(
                manufacturer=first.manufacturer,
                model_name=first.model_name,
            ),
        )

    assert service.list_products().total == 1

    assert service.list_products(
        active_only=False,
    ).total == 2


def test_update_nonexistent_product(
    service,
):

    with pytest.raises(ResourceNotFoundError):

        service.update_product(
            product_id=uuid4(),
            request=OEMProductUpdate(
                description="Updated description",
            ),
        )


def test_update_inactive_product_metadata(
    service,
    product_factory,
):

    original = product_factory()

    service.deactivate_product(original.id)

    updated = service.update_product(
        product_id=original.id,
        request=OEMProductUpdate(
            description="Inactive catalogue product",
        ),
    )

    assert updated.id == original.id

    assert updated.is_active is False

    assert updated.description == (
        "Inactive catalogue product"
    )

    assert service.list_products().total == 0


def test_failed_update_preserves_original_values(
    service,
    product_factory,
):

    first = product_factory()

    second = product_factory(
        model_name="PowerStore 3200T",
        description="Original description",
        product_family="PowerStore",
    )

    with pytest.raises(DuplicateResourceError):

        service.update_product(
            product_id=second.id,
            request=OEMProductUpdate(
                manufacturer=first.manufacturer,
                model_name=first.model_name,
                description="Should not be saved",
                product_family="Should not be saved",
            ),
        )

    retrieved = service.get_product(second.id)

    assert retrieved.model_dump() == second.model_dump()


def test_updated_product_visible_through_retrieval(
    service,
    product_factory,
    test_session_factory,
):

    original = product_factory()

    updated = service.update_product(
        product_id=original.id,
        request=OEMProductUpdate(
            description="Persisted updated description",
            category="Enterprise Storage",
        ),
    )

    another_service = OEMProductService(
        session_factory=test_session_factory,
    )

    retrieved = another_service.get_product(
        original.id
    )

    assert retrieved.model_dump() == updated.model_dump()

    assert retrieved.description == (
        "Persisted updated description"
    )

    assert retrieved.category == "Enterprise Storage"



# ==================================================
# Reusable OEM catalogue fixture
# ==================================================

@pytest.fixture
def sample_catalogue(service, product_factory):

    dell_storage_1 = product_factory(
        manufacturer="Dell Technologies",
        model_name="PowerStore 1200T",
        category="Storage",
        product_family="PowerStore",
        description="Enterprise storage system",
    )

    dell_storage_2 = product_factory(
        manufacturer="DELL TECHNOLOGIES",
        model_name="PowerStore 3200T",
        category="STORAGE",
        product_family="PowerStore",
        description="Enterprise storage system",
    )

    dell_server = product_factory(
        manufacturer="Dell Technologies",
        model_name="PowerEdge R760",
        category="Server",
        product_family="PowerEdge",
        description="Rack server",
    )

    hpe_server = product_factory(
        manufacturer="HPE",
        model_name="ProLiant DL380 Gen11",
        category="Server",
        product_family="ProLiant",
        description="Enterprise compute",
    )

    cisco_network = product_factory(
        manufacturer="Cisco",
        model_name="Nexus 9300",
        category="Networking",
        product_family="Nexus",
        description="Data center switch",
    )

    service.deactivate_product(dell_server.id)

    service.deactivate_product(cisco_network.id)

    return {
        "dell_storage_1": dell_storage_1,
        "dell_storage_2": dell_storage_2,
        "dell_server": dell_server,
        "hpe_server": hpe_server,
        "cisco_network": cisco_network,
    }



# ==================================================
# Catalogue listing and pagination tests
# ==================================================

def test_list_empty_catalogue(service):

    result = service.list_products()

    assert result.items == []
    assert result.total == 0
    assert result.offset == 0
    assert result.limit == 100
    assert result.has_more is False


def test_list_active_products_only(
    service,
    sample_catalogue,
):

    result = service.list_products()

    assert result.total == 3
    assert len(result.items) == 3

    assert all(
        product.is_active
        for product in result.items
    )

    assert {
        product.id
        for product in result.items
    } == {
        sample_catalogue["dell_storage_1"].id,
        sample_catalogue["dell_storage_2"].id,
        sample_catalogue["hpe_server"].id,
    }


def test_list_all_products(
    service,
    sample_catalogue,
):

    result = service.list_products(
        active_only=False,
    )

    assert result.total == 5
    assert len(result.items) == 5

    assert sum(
        product.is_active
        for product in result.items
    ) == 3

    assert {
        product.id
        for product in result.items
    } == {
        product.id
        for product in sample_catalogue.values()
    }


def test_list_products_pagination(
    service,
    sample_catalogue,
):

    first_page = service.list_products(
        offset=0,
        limit=2,
        active_only=False,
    )

    second_page = service.list_products(
        offset=2,
        limit=2,
        active_only=False,
    )

    third_page = service.list_products(
        offset=4,
        limit=2,
        active_only=False,
    )

    assert first_page.total == 5
    assert second_page.total == 5
    assert third_page.total == 5

    assert len(first_page.items) == 2
    assert len(second_page.items) == 2
    assert len(third_page.items) == 1

    assert first_page.has_more is True
    assert second_page.has_more is True
    assert third_page.has_more is False

    assert second_page.offset == 2
    assert second_page.limit == 2

    all_ids = [
        product.id
        for page in (
            first_page,
            second_page,
            third_page,
        )
        for product in page.items
    ]

    assert len(all_ids) == len(set(all_ids)) == 5

    assert set(all_ids) == {
        product.id
        for product in sample_catalogue.values()
    }


def test_list_products_offset_beyond_total(
    service,
    sample_catalogue,
):

    result = service.list_products(
        offset=10,
        limit=2,
        active_only=False,
    )

    assert result.items == []
    assert result.total == 5
    assert result.offset == 10
    assert result.has_more is False


def test_list_products_order_is_stable(
    service,
    sample_catalogue,
):

    first_result = service.list_products(
        active_only=False,
    )

    second_result = service.list_products(
        active_only=False,
    )

    assert [
        product.id
        for product in first_result.items
    ] == [
        product.id
        for product in second_result.items
    ]



# ==================================================
# Product keyword search tests
# ==================================================

def test_search_products_by_model_name(
    service,
    sample_catalogue,
):

    result = service.search_products(
        keyword="1200t",
    )

    assert result.total == 1

    assert result.items[0].id == (
        sample_catalogue["dell_storage_1"].id
    )


def test_search_products_by_manufacturer(
    service,
    sample_catalogue,
):

    result = service.search_products(
        keyword="  dell technologies  ",
    )

    assert result.total == 2

    assert {
        product.id
        for product in result.items
    } == {
        sample_catalogue["dell_storage_1"].id,
        sample_catalogue["dell_storage_2"].id,
    }


def test_search_products_by_product_family(
    service,
    product_factory,
):

    product = product_factory(
        manufacturer="Manufacturer A",
        model_name="Model X",
        category="Storage",
        product_family="UniqueFamily123",
    )

    result = service.search_products(
        keyword="uniquefamily123",
    )

    assert result.total == 1
    assert result.items[0].id == product.id


def test_search_products_by_category(
    service,
    sample_catalogue,
):

    result = service.search_products(
        keyword="storage",
    )

    assert result.total == 2

    assert all(
        product.category.lower() == "storage"
        for product in result.items
    )


def test_search_products_by_description(
    service,
    sample_catalogue,
):

    result = service.search_products(
        keyword="enterprise compute",
    )

    assert result.total == 1

    assert result.items[0].id == (
        sample_catalogue["hpe_server"].id
    )


def test_search_products_including_inactive(
    service,
    sample_catalogue,
):

    active_result = service.search_products(
        keyword="poweredge",
    )

    all_result = service.search_products(
        keyword="poweredge",
        active_only=False,
    )

    assert active_result.total == 0
    assert all_result.total == 1

    assert all_result.items[0].id == (
        sample_catalogue["dell_server"].id
    )

    assert all_result.items[0].is_active is False


def test_search_products_pagination(
    service,
    sample_catalogue,
):

    first_page = service.search_products(
        keyword="powerstore",
        offset=0,
        limit=1,
    )

    second_page = service.search_products(
        keyword="powerstore",
        offset=1,
        limit=1,
    )

    assert first_page.total == 2
    assert second_page.total == 2

    assert len(first_page.items) == 1
    assert len(second_page.items) == 1

    assert first_page.has_more is True
    assert second_page.has_more is False

    assert (
        first_page.items[0].id
        != second_page.items[0].id
    )

    assert {
        first_page.items[0].id,
        second_page.items[0].id,
    } == {
        sample_catalogue["dell_storage_1"].id,
        sample_catalogue["dell_storage_2"].id,
    }


def test_search_products_literal_wildcards_and_no_match(
    service,
    product_factory,
):

    literal_product = product_factory(
        model_name="Model A_100%",
    )

    other_product = product_factory(
        model_name="Model AB1000",
    )

    for keyword in ("%", "_", "A_100%"):

        result = service.search_products(
            keyword=keyword,
        )

        assert result.total == 1

        assert result.items[0].id == (
            literal_product.id
        )

        assert result.items[0].id != (
            other_product.id
        )

    empty_result = service.search_products(
        keyword="UnknownProduct12345",
    )

    assert empty_result.items == []
    assert empty_result.total == 0
    assert empty_result.has_more is False



# ==================================================
# Manufacturer filtering tests
# ==================================================

def test_filter_manufacturer_active_products(
    service,
    sample_catalogue,
):

    result = service.get_products_by_manufacturer(
        manufacturer="  dell technologies  ",
    )

    assert result.total == 2

    assert {
        product.id
        for product in result.items
    } == {
        sample_catalogue["dell_storage_1"].id,
        sample_catalogue["dell_storage_2"].id,
    }


def test_filter_manufacturer_all_products(
    service,
    sample_catalogue,
):

    result = service.get_products_by_manufacturer(
        manufacturer="DELL TECHNOLOGIES",
        active_only=False,
    )

    assert result.total == 3

    assert {
        product.id
        for product in result.items
    } == {
        sample_catalogue["dell_storage_1"].id,
        sample_catalogue["dell_storage_2"].id,
        sample_catalogue["dell_server"].id,
    }


def test_filter_manufacturer_pagination(
    service,
    sample_catalogue,
):

    first_page = service.get_products_by_manufacturer(
        manufacturer="Dell Technologies",
        offset=0,
        limit=2,
        active_only=False,
    )

    second_page = service.get_products_by_manufacturer(
        manufacturer="Dell Technologies",
        offset=2,
        limit=2,
        active_only=False,
    )

    assert first_page.total == 3
    assert second_page.total == 3

    assert len(first_page.items) == 2
    assert len(second_page.items) == 1

    assert first_page.has_more is True
    assert second_page.has_more is False

    assert {
        product.id
        for product in first_page.items
    }.isdisjoint({
        product.id
        for product in second_page.items
    })


def test_filter_manufacturer_no_match(
    service,
    sample_catalogue,
):

    for manufacturer in (
        "Unknown Manufacturer",
        "Dell",
    ):

        result = service.get_products_by_manufacturer(
            manufacturer=manufacturer,
        )

        assert result.total == 0
        assert result.items == []
        assert result.has_more is False



# ==================================================
# Category filtering tests
# ==================================================

def test_filter_category_active_products(
    service,
    sample_catalogue,
):

    result = service.get_products_by_category(
        category="  storage  ",
    )

    assert result.total == 2

    assert {
        product.id
        for product in result.items
    } == {
        sample_catalogue["dell_storage_1"].id,
        sample_catalogue["dell_storage_2"].id,
    }


def test_filter_category_all_products(
    service,
    sample_catalogue,
):

    active_result = service.get_products_by_category(
        category="SERVER",
    )

    all_result = service.get_products_by_category(
        category="SERVER",
        active_only=False,
    )

    assert active_result.total == 1
    assert all_result.total == 2

    assert active_result.items[0].id == (
        sample_catalogue["hpe_server"].id
    )

    assert {
        product.id
        for product in all_result.items
    } == {
        sample_catalogue["hpe_server"].id,
        sample_catalogue["dell_server"].id,
    }


def test_filter_category_pagination(
    service,
    sample_catalogue,
):

    first_page = service.get_products_by_category(
        category="Storage",
        offset=0,
        limit=1,
    )

    second_page = service.get_products_by_category(
        category="Storage",
        offset=1,
        limit=1,
    )

    assert first_page.total == 2
    assert second_page.total == 2

    assert len(first_page.items) == 1
    assert len(second_page.items) == 1

    assert first_page.has_more is True
    assert second_page.has_more is False

    assert (
        first_page.items[0].id
        != second_page.items[0].id
    )


def test_filter_category_no_match(
    service,
    sample_catalogue,
):

    for category in (
        "Unknown Category",
        "Stor",
    ):

        result = service.get_products_by_category(
            category=category,
        )

        assert result.total == 0
        assert result.items == []
        assert result.has_more is False



# ==================================================
# Manufacturer dropdown tests
# ==================================================

def test_get_manufacturers_empty_catalogue(
    service,
):

    assert service.get_manufacturers() == []


def test_get_manufacturers_active_only_normalized(
    service,
    sample_catalogue,
):

    manufacturers = service.get_manufacturers()

    normalized = [
        manufacturer.lower()
        for manufacturer in manufacturers
    ]

    assert len(manufacturers) == 2

    assert normalized == [
        "dell technologies",
        "hpe",
    ]


def test_get_manufacturers_all_normalized(
    service,
    sample_catalogue,
):

    manufacturers = service.get_manufacturers(
        active_only=False,
    )

    normalized = [
        manufacturer.lower()
        for manufacturer in manufacturers
    ]

    assert len(manufacturers) == 3

    assert normalized == [
        "cisco",
        "dell technologies",
        "hpe",
    ]



# ==================================================
# Category dropdown tests
# ==================================================

def test_get_categories_empty_catalogue(
    service,
):

    assert service.get_categories() == []


def test_get_categories_active_only_normalized(
    service,
    sample_catalogue,
):

    categories = service.get_categories()

    normalized = [
        category.lower()
        for category in categories
    ]

    assert len(categories) == 2

    assert normalized == [
        "server",
        "storage",
    ]


def test_get_categories_all_normalized(
    service,
    sample_catalogue,
):

    categories = service.get_categories(
        active_only=False,
    )

    normalized = [
        category.lower()
        for category in categories
    ]

    assert len(categories) == 3

    assert normalized == [
        "networking",
        "server",
        "storage",
    ]



# ==================================================
# Catalogue statistics tests
# ==================================================

def test_product_summary_empty_catalogue(
    service,
):

    summary = service.get_product_summary()

    assert summary.active == 0
    assert summary.inactive == 0
    assert summary.manufacturers == 0
    assert summary.categories == 0
    assert summary.total == 0
    assert summary.active_percentage == 0


def test_product_summary_populated_catalogue(
    service,
    sample_catalogue,
):

    summary = service.get_product_summary()

    assert summary.active == 3
    assert summary.inactive == 2
    assert summary.manufacturers == 3
    assert summary.categories == 3
    assert summary.total == 5

    assert summary.active_percentage == (
        pytest.approx(60.0)
    )


def test_product_summary_after_deactivation(
    service,
    sample_catalogue,
):

    service.deactivate_product(
        sample_catalogue["hpe_server"].id
    )

    summary = service.get_product_summary()

    assert summary.active == 2
    assert summary.inactive == 3
    assert summary.total == 5

    assert summary.manufacturers == 3
    assert summary.categories == 3

    assert summary.active_percentage == (
        pytest.approx(40.0)
    )


def test_product_summary_after_reactivation(
    service,
    sample_catalogue,
):

    service.activate_product(
        sample_catalogue["dell_server"].id
    )

    service.activate_product(
        sample_catalogue["cisco_network"].id
    )

    summary = service.get_product_summary()

    assert summary.active == 5
    assert summary.inactive == 0
    assert summary.total == 5

    assert summary.manufacturers == 3
    assert summary.categories == 3

    assert summary.active_percentage == (
        pytest.approx(100.0)
    )
