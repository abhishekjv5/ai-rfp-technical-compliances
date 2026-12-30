
from collections.abc import Callable
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.orm import sessionmaker

from backend.core.config import settings
from backend.core.exceptions import (
    DuplicateResourceError,
    ResourceNotFoundError,
    ValidationError,
)
from backend.models.oem_product import OEMProduct
from backend.models.oem_document import OEMDocument
from backend.schemas.oem_product import (
    OEMProductCreate,
    OEMProductUpdate,
)
from backend.services.oem_product_service import (
    OEMProductService,
)


TEST_DATABASE = "rfpdb_test"


# ==================================================
# Verification helpers
# ==================================================

def passed(message: str) -> None:
    print(f"[PASS] {message}")


def expect_error(
    expected_error: type[Exception],
    operation: Callable,
    message: str,
) -> None:

    try:
        operation()

    except expected_error:
        passed(message)

    else:
        raise AssertionError(
            f"Expected {expected_error.__name__}: "
            f"{message}"
        )


def get_database_counts(session_factory):

    with session_factory() as session:

        product_count = session.scalar(
            select(func.count(OEMProduct.id))
        )

        document_count = session.scalar(
            select(func.count(OEMDocument.id))
        )

        return (
            int(product_count),
            int(document_count),
        )


# ==================================================
# Main verification workflow
# ==================================================

def main() -> None:

    print("=" * 65)
    print("OEM PRODUCT SERVICE - PRACTICAL VERIFICATION")
    print("=" * 65)

    test_database_url = settings.database_url.set(
        database=TEST_DATABASE,
    )

    engine = create_engine(
        test_database_url,
        pool_pre_ping=True,
        echo=False,
    )

    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )

    created_product_ids = []
    created_document_ids = []

    verification_id = uuid4().hex[:12]

    initial_counts = None
    database_verified = False

    try:

        # ==============================================
        # 1. Database safety verification
        # ==============================================

        with engine.connect() as connection:

            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

        if database_name != TEST_DATABASE:

            raise RuntimeError(
                "Unsafe database connection. "
                "Verification stopped."
            )

        database_verified = True

        passed(
            f"Connected to dedicated database: "
            f"{database_name}"
        )

        initial_counts = get_database_counts(
            session_factory
        )

        if initial_counts != (0, 0):

            raise RuntimeError(
                "Verification requires an empty "
                "OEM product and document catalogue."
            )

        passed("Initial test catalogue is empty")

        service = OEMProductService(
            session_factory=session_factory,
        )

        # ==============================================
        # 2. Verify empty catalogue
        # ==============================================

        empty_summary = service.get_product_summary()

        assert empty_summary.total == 0
        assert service.list_products().total == 0

        passed("Empty catalogue response verified")

        # ==============================================
        # 3. Register five OEM products
        # ==============================================

        product_requests = [

            OEMProductCreate(
                manufacturer="Dell Technologies",
                model_name="PowerStore 1200T",
                category="Storage",
                product_family="PowerStore",
                description="Enterprise storage system",
            ),

            OEMProductCreate(
                manufacturer="DELL TECHNOLOGIES",
                model_name="PowerStore 3200T",
                category="STORAGE",
                product_family="PowerStore",
            ),

            OEMProductCreate(
                manufacturer="Dell Technologies",
                model_name="PowerEdge R760",
                category="Server",
                product_family="PowerEdge",
            ),

            OEMProductCreate(
                manufacturer="HPE",
                model_name="ProLiant DL380 Gen11",
                category="Server",
                product_family="ProLiant",
            ),

            OEMProductCreate(
                manufacturer="Cisco",
                model_name="Nexus 9300",
                category="Networking",
                product_family="Nexus",
            ),
        ]

        products = []

        for request in product_requests:

            product = service.create_product(
                request
            )

            created_product_ids.append(
                product.id
            )

            products.append(product)

            assert product.is_active is True

            passed(
                f"Registered: "
                f"{product.manufacturer} "
                f"{product.model_name}"
            )

        first_product = products[0]
        second_product = products[1]

        # ==============================================
        # 4. Verify committed database records
        # ==============================================

        with session_factory() as session:

            persisted_products = session.scalars(
                select(OEMProduct).where(
                    OEMProduct.id.in_(
                        created_product_ids
                    )
                )
            ).all()

            assert len(persisted_products) == 5

        passed(
            "Five products visible through "
            "an independent database session"
        )

        # ==============================================
        # 5. Verify duplicate registration protection
        # ==============================================

        expect_error(
            DuplicateResourceError,
            lambda: service.create_product(
                product_requests[0]
            ),
            "Exact duplicate registration rejected",
        )

        expect_error(
            DuplicateResourceError,
            lambda: service.create_product(
                OEMProductCreate(
                    manufacturer="dell technologies",
                    model_name="POWERSTORE 1200T",
                    category="Storage",
                )
            ),
            "Case-insensitive duplicate rejected",
        )

        assert service.list_products().total == 5

        # ==============================================
        # 6. Verify product retrieval
        # ==============================================

        retrieved = service.get_product(
            first_product.id
        )

        assert retrieved.id == first_product.id
        assert retrieved.model_name == (
            "PowerStore 1200T"
        )

        passed("Product retrieval by UUID verified")

        expect_error(
            ResourceNotFoundError,
            lambda: service.get_product(uuid4()),
            "Nonexistent product rejected",
        )

        # ==============================================
        # 7. Verify pagination
        # ==============================================

        page_one = service.list_products(
            offset=0,
            limit=2,
        )

        page_two = service.list_products(
            offset=2,
            limit=2,
        )

        page_three = service.list_products(
            offset=4,
            limit=2,
        )

        assert page_one.total == 5
        assert page_two.total == 5
        assert page_three.total == 5

        assert len(page_one.items) == 2
        assert len(page_two.items) == 2
        assert len(page_three.items) == 1

        assert page_one.has_more is True
        assert page_two.has_more is True
        assert page_three.has_more is False

        paginated_ids = {
            item.id
            for item in (
                page_one.items
                + page_two.items
                + page_three.items
            )
        }

        assert paginated_ids == set(
            created_product_ids
        )

        passed("Catalogue pagination verified")

        # ==============================================
        # 8. Verify product search
        # ==============================================

        search_results = service.search_products(
            keyword="powerstore",
        )

        assert search_results.total == 2

        assert {
            item.id
            for item in search_results.items
        } == {
            first_product.id,
            second_product.id,
        }

        passed("Case-insensitive product search verified")

        no_results = service.search_products(
            keyword="UnknownProduct12345",
        )

        assert no_results.total == 0
        assert len(no_results.items) == 0

        passed("Empty search response verified")

        # ==============================================
        # 9. Verify manufacturer filtering
        # ==============================================

        dell_products = (
            service.get_products_by_manufacturer(
                manufacturer="  dell technologies  ",
            )
        )

        assert dell_products.total == 3

        passed(
            "Case-insensitive manufacturer "
            "filtering verified"
        )

        # ==============================================
        # 10. Verify category filtering
        # ==============================================

        storage_products = (
            service.get_products_by_category(
                category="storage",
            )
        )

        assert storage_products.total == 2

        passed(
            "Case-insensitive category filtering verified"
        )

        # ==============================================
        # 11. Verify normalized dropdown values
        # ==============================================

        manufacturers = service.get_manufacturers()
        categories = service.get_categories()

        assert len(manufacturers) == 3
        assert len(categories) == 3

        assert {
            value.lower()
            for value in manufacturers
        } == {
            "dell technologies",
            "hpe",
            "cisco",
        }

        assert {
            value.lower()
            for value in categories
        } == {
            "storage",
            "server",
            "networking",
        }

        passed(
            "Normalized manufacturer and category "
            "values verified"
        )

        # ==============================================
        # 12. Verify catalogue statistics
        # ==============================================

        summary = service.get_product_summary()

        assert summary.active == 5
        assert summary.inactive == 0
        assert summary.total == 5
        assert summary.manufacturers == 3
        assert summary.categories == 3
        assert summary.active_percentage == 100

        passed("Initial catalogue statistics verified")

        # ==============================================
        # 13. Verify partial product update
        # ==============================================

        updated = service.update_product(
            product_id=first_product.id,
            request=OEMProductUpdate(
                description=(
                    "Updated enterprise storage "
                    "description"
                ),
                official_url="https://www.dell.com/",
            ),
        )

        assert updated.id == first_product.id

        assert updated.description == (
            "Updated enterprise storage description"
        )

        assert updated.manufacturer == (
            first_product.manufacturer
        )

        assert updated.model_name == (
            first_product.model_name
        )

        assert updated.category == (
            first_product.category
        )

        assert updated.official_url == (
            "https://www.dell.com/"
        )

        passed(
            "Partial product update preserved "
            "unchanged fields"
        )

        # ==============================================
        # 14. Verify nullable field clearing
        # ==============================================

        cleared = service.update_product(
            product_id=first_product.id,
            request=OEMProductUpdate(
                description=None,
            ),
        )

        assert cleared.description is None

        passed("Nullable field clearing verified")

        # ==============================================
        # 15. Verify duplicate update rejection
        # ==============================================

        expect_error(
            DuplicateResourceError,
            lambda: service.update_product(
                product_id=second_product.id,
                request=OEMProductUpdate(
                    manufacturer="dell technologies",
                    model_name="POWERSTORE 1200T",
                ),
            ),
            "Update creating duplicate identity rejected",
        )

        unchanged = service.get_product(
            second_product.id
        )

        assert unchanged.model_name == (
            "PowerStore 3200T"
        )

        passed(
            "Original product preserved after "
            "rejected update"
        )

        # ==============================================
        # 16. Verify capitalization update
        # ==============================================

        case_updated = service.update_product(
            product_id=first_product.id,
            request=OEMProductUpdate(
                manufacturer="DELL TECHNOLOGIES",
                model_name="POWERSTORE 1200T",
            ),
        )

        assert case_updated.id == first_product.id

        assert case_updated.manufacturer == (
            "DELL TECHNOLOGIES"
        )

        assert case_updated.model_name == (
            "POWERSTORE 1200T"
        )

        passed(
            "Capitalization update preserved product UUID"
        )

        # ==============================================
        # 17. Create associated document metadata
        # ==============================================

        document_id = uuid4()

        sample_content = (
            f"verification-document-{verification_id}"
        ).encode("utf-8")

        with session_factory.begin() as session:

            document = OEMDocument(
                id=document_id,
                product_id=first_product.id,
                file_name="verification_datasheet.pdf",
                file_path=(
                    f"oem/{first_product.id}/"
                    f"{document_id}.pdf"
                ),
                file_type="pdf",
                file_size=len(sample_content),
                file_hash=sha256(
                    sample_content
                ).hexdigest(),
                document_type="datasheet",
                document_version="verification-1",
                status="uploaded",
                is_active=True,
            )

            session.add(document)
            session.flush()

        created_document_ids.append(document_id)

        passed(
            "Associated OEM document metadata created"
        )

        # ==============================================
        # 18. Deactivate product
        # ==============================================

        deactivated = service.deactivate_product(
            first_product.id
        )

        assert deactivated.is_active is False
        assert deactivated.id == first_product.id

        passed("Product deactivation verified")

        # ==============================================
        # 19. Verify active catalogue filtering
        # ==============================================

        active_catalogue = service.list_products()

        complete_catalogue = service.list_products(
            active_only=False,
        )

        assert active_catalogue.total == 4
        assert complete_catalogue.total == 5

        assert first_product.id not in {
            item.id
            for item in active_catalogue.items
        }

        assert first_product.id in {
            item.id
            for item in complete_catalogue.items
        }

        passed(
            "Inactive product excluded from "
            "default catalogue"
        )

        active_search = service.search_products(
            keyword="powerstore",
        )

        complete_search = service.search_products(
            keyword="powerstore",
            active_only=False,
        )

        assert active_search.total == 1
        assert complete_search.total == 2

        passed(
            "Inactive product search filtering verified"
        )

        # ==============================================
        # 20. Verify updated statistics
        # ==============================================

        summary = service.get_product_summary()

        assert summary.active == 4
        assert summary.inactive == 1
        assert summary.total == 5
        assert summary.manufacturers == 3
        assert summary.categories == 3
        assert summary.active_percentage == 80

        passed(
            "Catalogue statistics after "
            "deactivation verified"
        )

        # ==============================================
        # 21. Verify inactive duplicate protection
        # ==============================================

        expect_error(
            DuplicateResourceError,
            lambda: service.create_product(
                product_requests[0]
            ),
            "Duplicate of inactive product rejected",
        )

        # ==============================================
        # 22. Verify deactivation idempotency
        # ==============================================

        repeated_deactivation = (
            service.deactivate_product(
                first_product.id
            )
        )

        assert repeated_deactivation.is_active is False

        assert repeated_deactivation.updated_at == (
            deactivated.updated_at
        )

        passed("Repeated deactivation is idempotent")

        # ==============================================
        # 23. Verify associated document preservation
        # ==============================================

        with session_factory() as session:

            preserved_document = session.get(
                OEMDocument,
                document_id,
            )

            assert preserved_document is not None

            assert preserved_document.product_id == (
                first_product.id
            )

            assert preserved_document.is_active is True

        passed(
            "Associated document metadata preserved "
            "after product deactivation"
        )

        # ==============================================
        # 24. Verify inactive metadata update
        # ==============================================

        inactive_updated = service.update_product(
            product_id=first_product.id,
            request=OEMProductUpdate(
                description="Inactive catalogue product",
            ),
        )

        assert inactive_updated.is_active is False

        assert inactive_updated.description == (
            "Inactive catalogue product"
        )

        passed("Inactive product metadata update verified")

        # ==============================================
        # 25. Reactivate product
        # ==============================================

        reactivated = service.activate_product(
            first_product.id
        )

        assert reactivated.id == first_product.id
        assert reactivated.is_active is True

        assert service.list_products().total == 5

        passed(
            "Product reactivation preserved original UUID"
        )

        # ==============================================
        # 26. Verify activation idempotency
        # ==============================================

        repeated_activation = service.activate_product(
            first_product.id
        )

        assert repeated_activation.is_active is True

        assert repeated_activation.updated_at == (
            reactivated.updated_at
        )

        passed("Repeated activation is idempotent")

        # ==============================================
        # 27. Verify relationship after reactivation
        # ==============================================

        with session_factory() as session:

            preserved_document = session.get(
                OEMDocument,
                document_id,
            )

            assert preserved_document is not None

            assert preserved_document.product_id == (
                first_product.id
            )

            assert preserved_document.is_active is True

        passed(
            "Original document relationship preserved "
            "after reactivation"
        )

        # ==============================================
        # 28. Verify invalid requests
        # ==============================================

        expect_error(
            ValidationError,
            lambda: service.list_products(offset=-1),
            "Invalid pagination offset rejected",
        )

        expect_error(
            ValidationError,
            lambda: service.list_products(limit=0),
            "Invalid pagination limit rejected",
        )

        expect_error(
            ValidationError,
            lambda: service.search_products("   "),
            "Empty search keyword rejected",
        )

        expect_error(
            ValidationError,
            lambda: service.list_products(
                active_only="true",
            ),
            "Invalid active-only filter rejected",
        )

        expect_error(
            ValidationError,
            lambda: service.get_product("invalid-uuid"),
            "Invalid product UUID rejected",
        )

        expect_error(
            ResourceNotFoundError,
            lambda: service.activate_product(uuid4()),
            "Activation of nonexistent product rejected",
        )

        expect_error(
            ResourceNotFoundError,
            lambda: service.deactivate_product(uuid4()),
            "Deactivation of nonexistent product rejected",
        )

        # ==============================================
        # 29. Verify final committed state
        # ==============================================

        final_summary = service.get_product_summary()

        assert final_summary.total == 5
        assert final_summary.active == 5
        assert final_summary.inactive == 0
        assert final_summary.active_percentage == 100

        assert get_database_counts(
            session_factory
        ) == (5, 1)

        passed("Final committed database state verified")

    finally:

        # ==============================================
        # 30. Targeted cleanup
        # ==============================================

        try:

            if database_verified and (
                created_document_ids
                or created_product_ids
            ):

                with session_factory.begin() as session:

                    if created_document_ids:

                        session.execute(
                            delete(OEMDocument).where(
                                OEMDocument.id.in_(
                                    created_document_ids
                                )
                            )
                        )

                    if created_product_ids:

                        session.execute(
                            delete(OEMProduct).where(
                                OEMProduct.id.in_(
                                    created_product_ids
                                )
                            )
                        )

                passed(
                    "Verification records cleaned up"
                )

                final_counts = get_database_counts(
                    session_factory
                )

                assert final_counts == initial_counts

                passed(
                    "Original database counts restored"
                )

        finally:

            engine.dispose()

    print()
    print("=" * 65)
    print("ALL OEM PRODUCT SERVICE VERIFICATIONS PASSED")
    print("=" * 65)


if __name__ == "__main__":
    main()
