
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from backend.models.oem_product import OEMProduct
from backend.repositories.base_repository import BaseRepository


class OEMProductRepository(BaseRepository[OEMProduct]):

    def __init__(self, session: Session) -> None:
        super().__init__(OEMProduct, session)

    # --------------------------------------------------
    # Internal validation and query helpers
    # --------------------------------------------------

    @staticmethod
    def _validate_pagination(offset: int, limit: int) -> None:
        if offset < 0:
            raise ValueError("Offset cannot be negative.")

        if not 1 <= limit <= 1000:
            raise ValueError(
                "Limit must be between 1 and 1000."
            )

    @staticmethod
    def _manufacturer_condition(manufacturer: str):
        return (
            func.lower(OEMProduct.manufacturer)
            == func.lower(manufacturer.strip())
        )

    @staticmethod
    def _category_condition(category: str):
        return (
            func.lower(OEMProduct.category)
            == func.lower(category.strip())
        )

    @staticmethod
    def _search_condition(keyword: str):
        keyword = keyword.strip()

        if not keyword:
            raise ValueError(
                "Search keyword cannot be empty."
            )

        return or_(
            OEMProduct.manufacturer.icontains(
                keyword, autoescape=True
            ),
            OEMProduct.model_name.icontains(
                keyword, autoescape=True
            ),
            OEMProduct.product_family.icontains(
                keyword, autoescape=True
            ),
            OEMProduct.category.icontains(
                keyword, autoescape=True
            ),
            OEMProduct.description.icontains(
                keyword, autoescape=True
            ),
        )

    # --------------------------------------------------
    # Product retrieval and locking
    # --------------------------------------------------

    def get_for_update(
        self,
        product_id: UUID,
    ) -> OEMProduct | None:

        statement = (
            select(OEMProduct)
            .where(OEMProduct.id == product_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def get_by_identity(
        self,
        manufacturer: str,
        model_name: str,
    ) -> OEMProduct | None:

        statement = select(OEMProduct).where(
            self._manufacturer_condition(manufacturer),
            func.lower(OEMProduct.model_name)
            == func.lower(model_name.strip()),
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def get_by_manufacturer_and_model(
        self,
        manufacturer: str,
        model_name: str,
    ) -> OEMProduct | None:

        statement = select(OEMProduct).where(
            OEMProduct.manufacturer
            == manufacturer.strip(),
            OEMProduct.model_name
            == model_name.strip(),
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    # --------------------------------------------------
    # Product listing and filtering
    # --------------------------------------------------

    def list_products(
        self,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> list[OEMProduct]:

        self._validate_pagination(offset, limit)

        statement = select(OEMProduct)

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        statement = (
            statement
            .order_by(
                OEMProduct.manufacturer,
                OEMProduct.model_name,
                OEMProduct.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_active_products(
        self,
        offset: int = 0,
        limit: int = 100,
    ) -> list[OEMProduct]:

        return self.list_products(
            offset=offset,
            limit=limit,
            active_only=True,
        )

    def get_by_manufacturer(
        self,
        manufacturer: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> list[OEMProduct]:

        self._validate_pagination(offset, limit)

        statement = select(OEMProduct).where(
            self._manufacturer_condition(manufacturer)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        statement = (
            statement
            .order_by(
                OEMProduct.model_name,
                OEMProduct.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_category(
        self,
        category: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> list[OEMProduct]:

        self._validate_pagination(offset, limit)

        statement = select(OEMProduct).where(
            self._category_condition(category)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        statement = (
            statement
            .order_by(
                OEMProduct.manufacturer,
                OEMProduct.model_name,
                OEMProduct.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    # --------------------------------------------------
    # Manufacturer and category discovery
    # --------------------------------------------------

    def get_manufacturers(
        self,
        active_only: bool = True,
    ) -> list[str]:

        normalized_manufacturer = func.lower(
            OEMProduct.manufacturer
        )

        statement = select(
            func.min(OEMProduct.manufacturer)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        statement = (
            statement
            .group_by(normalized_manufacturer)
            .order_by(normalized_manufacturer)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_categories(
        self,
        active_only: bool = True,
    ) -> list[str]:

        normalized_category = func.lower(
            OEMProduct.category
        )

        statement = select(
            func.min(OEMProduct.category)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        statement = (
            statement
            .group_by(normalized_category)
            .order_by(normalized_category)
        )

        return list(
            self.session.scalars(statement).all()
        )
    # --------------------------------------------------
    # Product search
    # --------------------------------------------------

    def search(
        self,
        keyword: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> list[OEMProduct]:

        self._validate_pagination(offset, limit)

        statement = select(OEMProduct).where(
            self._search_condition(keyword)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        statement = (
            statement
            .order_by(
                OEMProduct.manufacturer,
                OEMProduct.model_name,
                OEMProduct.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    # --------------------------------------------------
    # Product counting
    # --------------------------------------------------

    def count_products(
        self,
        active_only: bool = True,
    ) -> int:

        statement = select(
            func.count(OEMProduct.id)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        return int(
            self.session.execute(statement).scalar_one()
        )

    def count_by_manufacturer(
        self,
        manufacturer: str,
        active_only: bool = True,
    ) -> int:

        statement = select(
            func.count(OEMProduct.id)
        ).where(
            self._manufacturer_condition(manufacturer)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        return int(
            self.session.execute(statement).scalar_one()
        )

    def count_by_category(
        self,
        category: str,
        active_only: bool = True,
    ) -> int:

        statement = select(
            func.count(OEMProduct.id)
        ).where(
            self._category_condition(category)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        return int(
            self.session.execute(statement).scalar_one()
        )

    def count_search_results(
        self,
        keyword: str,
        active_only: bool = True,
    ) -> int:

        statement = select(
            func.count(OEMProduct.id)
        ).where(
            self._search_condition(keyword)
        )

        if active_only:
            statement = statement.where(
                OEMProduct.is_active.is_(True)
            )

        return int(
            self.session.execute(statement).scalar_one()
        )

    # --------------------------------------------------
    # Product catalogue statistics
    # --------------------------------------------------

    def get_product_summary(self) -> dict[str, int]:

        statement = select(
            func.count(OEMProduct.id)
            .filter(OEMProduct.is_active.is_(True))
            .label("active"),

            func.count(OEMProduct.id)
            .filter(OEMProduct.is_active.is_(False))
            .label("inactive"),

            func.count(
                func.distinct(
                    func.lower(OEMProduct.manufacturer)
                )
            ).label("manufacturers"),

            func.count(
                func.distinct(
                    func.lower(OEMProduct.category)
                )
            ).label("categories"),
        )

        result = (
            self.session.execute(statement)
            .mappings()
            .one()
        )

        return {
            "active": int(result["active"]),
            "inactive": int(result["inactive"]),
            "manufacturers": int(
                result["manufacturers"]
            ),
            "categories": int(
                result["categories"]
            ),
        }

    # --------------------------------------------------
    # Product lifecycle operations
    # --------------------------------------------------

    def set_active_status(
        self,
        product_id: UUID,
        is_active: bool,
    ) -> OEMProduct | None:

        product = self.get_by_id(product_id)

        if product is None:
            return None

        product.is_active = is_active

        self.session.flush()

        return product
