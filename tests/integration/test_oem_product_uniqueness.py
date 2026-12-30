
import pytest

from sqlalchemy.exc import IntegrityError

from backend.models.oem_product import OEMProduct
from backend.repositories.oem_product_repository import (
    OEMProductRepository,
)


pytestmark = pytest.mark.integration


UNIQUE_INDEX_NAME = (
    "uq_oem_products_manufacturer_model_ci"
)


# ==================================================
# Fixtures and helper functions
# ==================================================

@pytest.fixture
def repository(db_session):
    return OEMProductRepository(db_session)


def create_product(
    manufacturer="Dell Technologies",
    model_name="PowerStore 1200T",
    category="Storage",
    is_active=True,
):
    return OEMProduct(
        manufacturer=manufacturer,
        model_name=model_name,
        category=category,
        is_active=is_active,
    )


def assert_unique_violation(
    error: IntegrityError,
) -> None:

    original_error = error.orig

    assert original_error.sqlstate == "23505"

    assert (
        original_error.diag.constraint_name
        == UNIQUE_INDEX_NAME
    )

    assert (
        original_error.diag.table_name
        == "oem_products"
    )


# ==================================================
# 1. Reject exact duplicate product
# ==================================================

def test_reject_exact_duplicate(
    db_session,
    repository,
):
    repository.add(create_product())

    with pytest.raises(IntegrityError) as exc_info:

        with db_session.begin_nested():

            repository.add(create_product())

    assert_unique_violation(exc_info.value)


# ==================================================
# 2. Reject manufacturer capitalization duplicate
# ==================================================

def test_reject_manufacturer_case_duplicate(
    db_session,
    repository,
):
    repository.add(create_product())

    with pytest.raises(IntegrityError) as exc_info:

        with db_session.begin_nested():

            repository.add(
                create_product(
                    manufacturer="DELL TECHNOLOGIES",
                )
            )

    assert_unique_violation(exc_info.value)


# ==================================================
# 3. Reject model capitalization duplicate
# ==================================================

def test_reject_model_case_duplicate(
    db_session,
    repository,
):
    repository.add(create_product())

    with pytest.raises(IntegrityError) as exc_info:

        with db_session.begin_nested():

            repository.add(
                create_product(
                    model_name="powerstore 1200t",
                )
            )

    assert_unique_violation(exc_info.value)


# ==================================================
# 4. Reject capitalization changes in both fields
# ==================================================

def test_reject_combined_case_duplicate(
    db_session,
    repository,
):
    repository.add(create_product())

    with pytest.raises(IntegrityError) as exc_info:

        with db_session.begin_nested():

            repository.add(
                create_product(
                    manufacturer="dell technologies",
                    model_name="POWERSTORE 1200T",
                )
            )

    assert_unique_violation(exc_info.value)


# ==================================================
# 5. Reject duplicate of inactive product
# ==================================================

def test_reject_duplicate_of_inactive_product(
    db_session,
    repository,
):
    original = repository.add(
        create_product(
            is_active=False,
        )
    )

    assert original.is_active is False

    with pytest.raises(IntegrityError) as exc_info:

        with db_session.begin_nested():

            repository.add(
                create_product(
                    manufacturer="DELL TECHNOLOGIES",
                    model_name="powerstore 1200t",
                    is_active=True,
                )
            )

    assert_unique_violation(exc_info.value)


# ==================================================
# 6. Allow same manufacturer with different models
# ==================================================

def test_allow_same_manufacturer_different_models(
    repository,
):
    first = repository.add(
        create_product(
            model_name="PowerStore 1200T",
        )
    )

    second = repository.add(
        create_product(
            manufacturer="DELL TECHNOLOGIES",
            model_name="PowerStore 3200T",
        )
    )

    assert first.id != second.id

    assert repository.count_by_manufacturer(
        "Dell Technologies",
        active_only=False,
    ) == 2


# ==================================================
# 7. Allow different manufacturers with same model
# ==================================================

def test_allow_different_manufacturers_same_model(
    repository,
):
    first = repository.add(
        create_product(
            manufacturer="Dell Technologies",
        )
    )

    second = repository.add(
        create_product(
            manufacturer="Test Manufacturer",
        )
    )

    assert first.id != second.id

    assert first.model_name == second.model_name

    assert repository.count_products(
        active_only=False,
    ) == 2


# ==================================================
# 8. Reject update that creates duplicate identity
# ==================================================

def test_reject_update_creating_duplicate(
    db_session,
    repository,
):
    first = repository.add(
        create_product(
            model_name="PowerStore 1200T",
        )
    )

    second = repository.add(
        create_product(
            model_name="PowerStore 3200T",
        )
    )

    second_id = second.id

    with pytest.raises(IntegrityError) as exc_info:

        with db_session.begin_nested():

            second.manufacturer = "DELL TECHNOLOGIES"
            second.model_name = "powerstore 1200t"

            db_session.flush()

    assert_unique_violation(exc_info.value)

    restored = repository.get_by_id(second_id)

    assert restored is not None

    assert restored.manufacturer == "Dell Technologies"

    assert restored.model_name == "PowerStore 3200T"

    assert first.model_name == "PowerStore 1200T"

    assert repository.count_products(
        active_only=False,
    ) == 2


# ==================================================
# 9. Allow capitalization update of the same record
# ==================================================

def test_allow_case_update_of_same_product(
    db_session,
    repository,
):
    product = repository.add(create_product())

    original_id = product.id

    product.manufacturer = "DELL TECHNOLOGIES"
    product.model_name = "POWERSTORE 1200T"

    db_session.flush()
    db_session.refresh(product)

    assert product.id == original_id

    assert product.manufacturer == "DELL TECHNOLOGIES"

    assert product.model_name == "POWERSTORE 1200T"

    result = repository.get_by_identity(
        "dell technologies",
        "powerstore 1200t",
    )

    assert result is not None
    assert result.id == original_id

    assert repository.count_products(
        active_only=False,
    ) == 1


# ==================================================
# 10. Preserve original record after duplicate error
# ==================================================

def test_original_product_preserved_after_error(
    db_session,
    repository,
):
    original = repository.add(create_product())

    original_id = original.id

    with pytest.raises(IntegrityError) as exc_info:

        with db_session.begin_nested():

            repository.add(
                create_product(
                    manufacturer="dell technologies",
                    model_name="POWERSTORE 1200T",
                )
            )

    assert_unique_violation(exc_info.value)

    result = repository.get_by_identity(
        "Dell Technologies",
        "PowerStore 1200T",
    )

    assert result is not None
    assert result.id == original_id

    assert result.manufacturer == "Dell Technologies"
    assert result.model_name == "PowerStore 1200T"
    assert result.is_active is True

    assert repository.count_products(
        active_only=False,
    ) == 1
