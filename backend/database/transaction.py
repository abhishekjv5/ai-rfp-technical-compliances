
from collections.abc import Callable, Generator
from contextlib import contextmanager

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.core.exceptions import (
    DatabaseOperationError,
)

from backend.core.logging_config import get_logger

from backend.database.connection import SessionLocal


logger = get_logger(__name__)


class TransactionManager:
    """Manage database sessions and transactions."""

    def __init__(
        self,
        session_factory: Callable[[], Session] | None = None,
    ) -> None:

        self.session_factory = (
            SessionLocal
            if session_factory is None
            else session_factory
        )

    @contextmanager
    def transaction(
        self,
    ) -> Generator[Session, None, None]:

        try:

            with self.session_factory() as session:

                with session.begin():

                    yield session

        except SQLAlchemyError as exc:

            logger.error(
                "Database transaction failed: "
                "error_type=%s",
                type(exc).__name__,
            )

            raise DatabaseOperationError(
                "The database operation could not be completed."
            ) from exc
