
from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.core.exceptions import (
    DatabaseOperationError,
    DuplicateResourceError,
    ResourceNotFoundError,
    ValidationError,
)
from backend.core.logging_config import get_logger
from backend.database.transaction import TransactionManager
from backend.models.oem_product import OEMProduct
from backend.repositories.oem_product_repository import (
    OEMProductRepository,
)
from backend.schemas.oem_product import (
    OEMProductCreate,
    OEMProductUpdate,
    OEMProductResponse,
    OEMProductListResponse,
    OEMProductSummary,
)


logger = get_logger(__name__)


class OEMProductService:

    UNIQUE_PRODUCT_INDEX = (
        "uq_oem_products_manufacturer_model_ci"
    )

    # ==================================================
    # Initialization
    # ==================================================

    def __init__(
        self,
        session_factory: Callable[[], Session] | None = None,
    ) -> None:

        self.transaction_manager = TransactionManager(
            session_factory=session_factory,
        )

    # ==================================================
    # Internal validation helpers
    # ==================================================

    @staticmethod
    def _validate_product_id(
        product_id: UUID,
    ) -> None:

        if not isinstance(product_id, UUID):
            raise ValidationError(
                "Product ID must be a valid UUID."
            )

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
    ) -> None:

        if type(offset) is not int or offset < 0:
            raise ValidationError(
                "Offset must be a non-negative integer."
            )

        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValidationError(
                "Limit must be an integer between 1 and 1000."
            )

    @staticmethod
    def _validate_active_only(
        active_only: bool,
    ) -> None:

        if type(active_only) is not bool:
            raise ValidationError(
                "Active-only filter must be a boolean."
            )

    @staticmethod
    def _validate_text(
        value: str,
        field_name: str,
        max_length: int,
    ) -> str:

        if not isinstance(value, str):
            raise ValidationError(
                f"{field_name} must be a string."
            )

        value = value.strip()

        if not value:
            raise ValidationError(
                f"{field_name} cannot be empty."
            )

        if len(value) > max_length:
            raise ValidationError(
                f"{field_name} cannot exceed "
                f"{max_length} characters."
            )

        return value

    # ==================================================
    # Internal product retrieval
    # ==================================================

    @staticmethod
    def _get_required_product(
        repository: OEMProductRepository,
        product_id: UUID,
        for_update: bool = False,
    ) -> OEMProduct:

        if for_update:
            product = repository.get_for_update(
                product_id
            )
        else:
            product = repository.get_by_id(
                product_id
            )

        if product is None:
            raise ResourceNotFoundError(
                "OEM product was not found."
            )

        return product

    # ==================================================
    # Duplicate error identification
    # ==================================================

    @classmethod
    def _is_duplicate_product_error(
        cls,
        error: DatabaseOperationError,
    ) -> bool:

        cause = error.__cause__

        if not isinstance(cause, IntegrityError):
            return False

        original_error = cause.orig

        if getattr(
            original_error,
            "sqlstate",
            None,
        ) != "23505":
            return False

        diagnostics = getattr(
            original_error,
            "diag",
            None,
        )

        return (
            getattr(
                diagnostics,
                "constraint_name",
                None,
            ) == cls.UNIQUE_PRODUCT_INDEX

            and getattr(
                diagnostics,
                "table_name",
                None,
            ) == "oem_products"
        )

    # ==================================================
    # Response construction
    # ==================================================

    @staticmethod
    def _build_list_response(
        products: list[OEMProduct],
        total: int,
        offset: int,
        limit: int,
    ) -> OEMProductListResponse:

        return OEMProductListResponse(
            items=[
                OEMProductResponse.model_validate(
                    product
                )
                for product in products
            ],
            total=total,
            offset=offset,
            limit=limit,
        )

    # ==================================================
    # 1. Create OEM product
    # ==================================================

    def create_product(
        self,
        request: OEMProductCreate,
    ) -> OEMProductResponse:

        if not isinstance(request, OEMProductCreate):
            raise ValidationError(
                "Invalid OEM product creation request."
            )

        try:

            with self.transaction_manager.transaction() as session:

                repository = OEMProductRepository(
                    session
                )

                existing_product = (
                    repository.get_by_identity(
                        manufacturer=request.manufacturer,
                        model_name=request.model_name,
                    )
                )

                if existing_product is not None:
                    raise DuplicateResourceError(
                        "An OEM product with this "
                        "manufacturer and model already exists."
                    )

                product = OEMProduct(
                    **request.model_dump(),
                    is_active=True,
                )

                repository.add(product)
                repository.refresh(product)

                response = (
                    OEMProductResponse.model_validate(
                        product
                    )
                )

        except DatabaseOperationError as error:

            if self._is_duplicate_product_error(error):
                raise DuplicateResourceError(
                    "An OEM product with this "
                    "manufacturer and model already exists."
                ) from error

            raise

        logger.info(
            "OEM product created: product_id=%s",
            response.id,
        )

        return response

    # ==================================================
    # 2. Retrieve OEM product
    # ==================================================

    def get_product(
        self,
        product_id: UUID,
    ) -> OEMProductResponse:

        self._validate_product_id(product_id)

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            product = self._get_required_product(
                repository=repository,
                product_id=product_id,
            )

            return OEMProductResponse.model_validate(
                product
            )

    # ==================================================
    # 3. Update OEM product
    # ==================================================

    def update_product(
        self,
        product_id: UUID,
        request: OEMProductUpdate,
    ) -> OEMProductResponse:

        self._validate_product_id(product_id)

        if not isinstance(request, OEMProductUpdate):
            raise ValidationError(
                "Invalid OEM product update request."
            )

        updates = request.model_dump(
            exclude_unset=True,
        )

        try:

            with self.transaction_manager.transaction() as session:

                repository = OEMProductRepository(
                    session
                )

                product = self._get_required_product(
                    repository=repository,
                    product_id=product_id,
                    for_update=True,
                )

                manufacturer = updates.get(
                    "manufacturer",
                    product.manufacturer,
                )

                model_name = updates.get(
                    "model_name",
                    product.model_name,
                )

                existing_product = (
                    repository.get_by_identity(
                        manufacturer=manufacturer,
                        model_name=model_name,
                    )
                )

                if (
                    existing_product is not None
                    and existing_product.id != product.id
                ):
                    raise DuplicateResourceError(
                        "An OEM product with this "
                        "manufacturer and model already exists."
                    )

                for field_name, value in updates.items():
                    setattr(
                        product,
                        field_name,
                        value,
                    )

                session.flush()
                repository.refresh(product)

                response = (
                    OEMProductResponse.model_validate(
                        product
                    )
                )

        except DatabaseOperationError as error:

            if self._is_duplicate_product_error(error):
                raise DuplicateResourceError(
                    "An OEM product with this "
                    "manufacturer and model already exists."
                ) from error

            raise

        logger.info(
            "OEM product updated: product_id=%s",
            response.id,
        )

        return response

    # ==================================================
    # 4. List OEM products
    # ==================================================

    def list_products(
        self,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> OEMProductListResponse:

        self._validate_pagination(offset, limit)
        self._validate_active_only(active_only)

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            products = repository.list_products(
                offset=offset,
                limit=limit,
                active_only=active_only,
            )

            total = repository.count_products(
                active_only=active_only,
            )

            return self._build_list_response(
                products=products,
                total=total,
                offset=offset,
                limit=limit,
            )

    # ==================================================
    # 5. Search OEM products
    # ==================================================

    def search_products(
        self,
        keyword: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> OEMProductListResponse:

        keyword = self._validate_text(
            value=keyword,
            field_name="Search keyword",
            max_length=255,
        )

        self._validate_pagination(offset, limit)
        self._validate_active_only(active_only)

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            products = repository.search(
                keyword=keyword,
                offset=offset,
                limit=limit,
                active_only=active_only,
            )

            total = repository.count_search_results(
                keyword=keyword,
                active_only=active_only,
            )

            return self._build_list_response(
                products=products,
                total=total,
                offset=offset,
                limit=limit,
            )

    # ==================================================
    # 6. Filter products by manufacturer
    # ==================================================

    def get_products_by_manufacturer(
        self,
        manufacturer: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> OEMProductListResponse:

        manufacturer = self._validate_text(
            value=manufacturer,
            field_name="Manufacturer",
            max_length=255,
        )

        self._validate_pagination(offset, limit)
        self._validate_active_only(active_only)

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            products = repository.get_by_manufacturer(
                manufacturer=manufacturer,
                offset=offset,
                limit=limit,
                active_only=active_only,
            )

            total = repository.count_by_manufacturer(
                manufacturer=manufacturer,
                active_only=active_only,
            )

            return self._build_list_response(
                products=products,
                total=total,
                offset=offset,
                limit=limit,
            )

    # ==================================================
    # 7. Filter products by category
    # ==================================================

    def get_products_by_category(
        self,
        category: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> OEMProductListResponse:

        category = self._validate_text(
            value=category,
            field_name="Category",
            max_length=100,
        )

        self._validate_pagination(offset, limit)
        self._validate_active_only(active_only)

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            products = repository.get_by_category(
                category=category,
                offset=offset,
                limit=limit,
                active_only=active_only,
            )

            total = repository.count_by_category(
                category=category,
                active_only=active_only,
            )

            return self._build_list_response(
                products=products,
                total=total,
                offset=offset,
                limit=limit,
            )

    # ==================================================
    # 8. Retrieve manufacturers
    # ==================================================

    def get_manufacturers(
        self,
        active_only: bool = True,
    ) -> list[str]:

        self._validate_active_only(active_only)

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            return repository.get_manufacturers(
                active_only=active_only,
            )

    # ==================================================
    # 9. Retrieve categories
    # ==================================================

    def get_categories(
        self,
        active_only: bool = True,
    ) -> list[str]:

        self._validate_active_only(active_only)

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            return repository.get_categories(
                active_only=active_only,
            )

    # ==================================================
    # 10. Retrieve catalogue summary
    # ==================================================

    def get_product_summary(
        self,
    ) -> OEMProductSummary:

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            summary = repository.get_product_summary()

            return OEMProductSummary(**summary)



    # ==================================================
    # Internal product lifecycle management
    # ==================================================

    def _change_product_active_status(
        self,
        product_id: UUID,
        is_active: bool,
    ) -> OEMProductResponse:

        self._validate_product_id(product_id)

        if type(is_active) is not bool:
            raise ValidationError(
                "Product active status must be a boolean."
            )

        status_changed = False

        with self.transaction_manager.transaction() as session:

            repository = OEMProductRepository(
                session
            )

            product = self._get_required_product(
                repository=repository,
                product_id=product_id,
                for_update=True,
            )

            if product.is_active != is_active:

                product.is_active = is_active

                session.flush()

                repository.refresh(product)

                status_changed = True

            response = (
                OEMProductResponse.model_validate(
                    product
                )
            )

        if status_changed:

            logger.info(
                "OEM product status changed: "
                "product_id=%s, is_active=%s",
                response.id,
                response.is_active,
            )

        else:

            logger.debug(
                "OEM product status unchanged: "
                "product_id=%s, is_active=%s",
                response.id,
                response.is_active,
            )

        return response

    # ==================================================
    # 11. Activate OEM product
    # ==================================================

    def activate_product(
        self,
        product_id: UUID,
    ) -> OEMProductResponse:

        return self._change_product_active_status(
            product_id=product_id,
            is_active=True,
        )

    # ==================================================
    # 12. Deactivate OEM product
    # ==================================================

    def deactivate_product(
        self,
        product_id: UUID,
    ) -> OEMProductResponse:

        return self._change_product_active_status(
            product_id=product_id,
            is_active=False,
        )
