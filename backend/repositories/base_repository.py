
from typing import Generic, TypeVar
from uuid import UUID

from sqlalchemy import select, func, inspect
from sqlalchemy.orm import Session

from backend.database.base import Base


ModelType = TypeVar("ModelType", bound=Base)


class BaseRepository(Generic[ModelType]):
    """
    Generic repository providing common database operations
    for application models.

    Transaction management is handled by the service layer.
    """

    def __init__(
        self,
        model: type[ModelType],
        session: Session
    ) -> None:
        self.model = model
        self.session = session

    def add(self, instance: ModelType) -> ModelType:
        """Add a new record to the database session."""

        self.session.add(instance)
        self.session.flush()

        return instance

    def get_by_id(self, record_id: UUID) -> ModelType | None:
        """Retrieve a record using its primary key."""

        return self.session.get(self.model, record_id)

    def get_all(
        self,
        offset: int = 0,
        limit: int = 100
    ) -> list[ModelType]:
        """Retrieve records with pagination."""

        if offset < 0:
            raise ValueError("Offset cannot be negative.")

        if not 1 <= limit <= 1000:
            raise ValueError("Limit must be between 1 and 1000.")

        primary_keys = inspect(self.model).primary_key

        statement = (
            select(self.model)
            .order_by(*primary_keys)
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count(self) -> int:
        """Return the total number of records."""

        statement = (
            select(func.count())
            .select_from(self.model)
        )

        return self.session.execute(statement).scalar_one()

    def exists(self, record_id: UUID) -> bool:
        """Check whether a record exists."""

        return self.get_by_id(record_id) is not None

    def refresh(self, instance: ModelType) -> ModelType:
        """Reload an instance from the database."""

        self.session.refresh(instance)

        return instance
