
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session

from backend.models.oem_document import OEMDocument
from backend.models.oem_product import OEMProduct
from backend.repositories.base_repository import BaseRepository


class OEMDocumentRepository(BaseRepository[OEMDocument]):
    """
    Repository for managing OEM technical documentation.

    Responsibilities:
        - Document retrieval
        - Duplicate detection
        - Combined filtering and search
        - Pagination and filtered counts
        - Document statistics
        - Row-level locking
        - Processing eligibility
        - Document lifecycle persistence

    Transaction commits and business-level state transitions
    are managed by the service layer.
    """

    VALID_STATUSES = {
        "uploaded",
        "processing",
        "processed",
        "failed",
    }

    def __init__(self, session: Session) -> None:

        super().__init__(OEMDocument, session)

    # =====================================================
    # VALIDATION HELPERS
    # =====================================================

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
    ) -> None:

        if type(offset) is not int or offset < 0:
            raise ValueError(
                "Offset must be a non-negative integer."
            )

        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError(
                "Limit must be between 1 and 1000."
            )

    @staticmethod
    def _validate_active_only(
        active_only: bool,
    ) -> None:

        if type(active_only) is not bool:
            raise ValueError(
                "Active only must be a boolean."
            )

    @classmethod
    def _validate_status(
        cls,
        status: str,
    ) -> None:

        if (
            not isinstance(status, str)
            or status not in cls.VALID_STATUSES
        ):
            raise ValueError(
                "Invalid document status."
            )

    @staticmethod
    def _normalize_filter(
        value: str,
        field_name: str,
        max_length: int,
    ) -> str:

        if not isinstance(value, str):
            raise ValueError(
                f"{field_name} must be a string."
            )

        value = value.strip()

        if not value:
            raise ValueError(
                f"{field_name} cannot be empty."
            )

        if len(value) > max_length:
            raise ValueError(
                f"{field_name} cannot exceed "
                f"{max_length} characters."
            )

        return value

    # =====================================================
    # REUSABLE FILTER CONDITIONS
    # =====================================================

    def _build_filters(
        self,
        product_id: UUID,
        *,
        document_type: str | None = None,
        status: str | None = None,
        document_version: str | None = None,
        search: str | None = None,
        active_only: bool = True,
    ) -> list:

        self._validate_active_only(active_only)

        conditions = [
            OEMDocument.product_id == product_id
        ]

        if active_only:
            conditions.append(
                OEMDocument.is_active.is_(True)
            )

        if document_type is not None:

            document_type = self._normalize_filter(
                document_type,
                "Document type",
                50,
            )

            conditions.append(
                func.lower(OEMDocument.document_type)
                == document_type.lower()
            )

        if status is not None:

            self._validate_status(status)

            conditions.append(
                OEMDocument.status == status
            )

        if document_version is not None:

            document_version = self._normalize_filter(
                document_version,
                "Document version",
                100,
            )

            conditions.append(
                OEMDocument.document_version
                == document_version
            )

        if search is not None:

            search = self._normalize_filter(
                search,
                "Search",
                255,
            )

            conditions.append(
                or_(
                    OEMDocument.file_name.icontains(
                        search,
                        autoescape=True,
                    ),
                    OEMDocument.document_type.icontains(
                        search,
                        autoescape=True,
                    ),
                    OEMDocument.document_version.icontains(
                        search,
                        autoescape=True,
                    ),
                )
            )

        return conditions

    # =====================================================
    # ROW-LEVEL LOCKING
    # =====================================================

    def get_for_update(
        self,
        document_id: UUID,
    ) -> OEMDocument | None:

        statement = (
            select(OEMDocument)
            .where(
                OEMDocument.id == document_id
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    # =====================================================
    # COMBINED FILTERING
    # =====================================================

    def list_documents(
        self,
        product_id: UUID,
        offset: int = 0,
        limit: int = 100,
        *,
        document_type: str | None = None,
        status: str | None = None,
        document_version: str | None = None,
        search: str | None = None,
        active_only: bool = True,
    ) -> list[OEMDocument]:

        self._validate_pagination(offset, limit)

        conditions = self._build_filters(
            product_id,
            document_type=document_type,
            status=status,
            document_version=document_version,
            search=search,
            active_only=active_only,
        )

        statement = (
            select(OEMDocument)
            .where(*conditions)
            .order_by(
                OEMDocument.uploaded_at.desc(),
                OEMDocument.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count_documents(
        self,
        product_id: UUID,
        *,
        document_type: str | None = None,
        status: str | None = None,
        document_version: str | None = None,
        search: str | None = None,
        active_only: bool = True,
    ) -> int:

        conditions = self._build_filters(
            product_id,
            document_type=document_type,
            status=status,
            document_version=document_version,
            search=search,
            active_only=active_only,
        )

        statement = (
            select(func.count())
            .select_from(OEMDocument)
            .where(*conditions)
        )

        return self.session.execute(
            statement
        ).scalar_one()

    # =====================================================
    # EXISTING RETRIEVAL METHODS
    # =====================================================

    def get_by_product(
        self,
        product_id: UUID,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> list[OEMDocument]:

        return self.list_documents(
            product_id,
            offset=offset,
            limit=limit,
            active_only=active_only,
        )

    def get_by_file_hash(
        self,
        product_id: UUID,
        file_hash: str,
    ) -> OEMDocument | None:

        statement = (
            select(OEMDocument)
            .where(
                OEMDocument.product_id == product_id,
                OEMDocument.file_hash == file_hash,
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def get_by_document_type(
        self,
        product_id: UUID,
        document_type: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> list[OEMDocument]:

        document_type = self._normalize_filter(
            document_type,
            "Document type",
            50,
        )

        return self.list_documents(
            product_id,
            offset=offset,
            limit=limit,
            document_type=document_type,
            active_only=active_only,
        )

    def get_by_status(
        self,
        product_id: UUID,
        status: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> list[OEMDocument]:

        self._validate_status(status)

        return self.list_documents(
            product_id,
            offset=offset,
            limit=limit,
            status=status,
            active_only=active_only,
        )

    def get_by_version(
        self,
        product_id: UUID,
        document_version: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = False,
    ) -> list[OEMDocument]:

        document_version = self._normalize_filter(
            document_version,
            "Document version",
            100,
        )

        return self.list_documents(
            product_id,
            offset=offset,
            limit=limit,
            document_version=document_version,
            active_only=active_only,
        )

    def search_documents(
        self,
        product_id: UUID,
        search: str,
        offset: int = 0,
        limit: int = 100,
        active_only: bool = True,
    ) -> list[OEMDocument]:

        search = self._normalize_filter(
            search,
            "Search",
            255,
        )

        return self.list_documents(
            product_id,
            offset=offset,
            limit=limit,
            search=search,
            active_only=active_only,
        )

    # =====================================================
    # DOCUMENT COUNTS
    # =====================================================

    def count_by_product(
        self,
        product_id: UUID,
        active_only: bool = True,
    ) -> int:

        return self.count_documents(
            product_id,
            active_only=active_only,
        )

    def count_by_document_type(
        self,
        product_id: UUID,
        document_type: str,
        active_only: bool = True,
    ) -> int:

        document_type = self._normalize_filter(
            document_type,
            "Document type",
            50,
        )

        return self.count_documents(
            product_id,
            document_type=document_type,
            active_only=active_only,
        )

    def count_by_status(
        self,
        product_id: UUID,
        status: str,
        active_only: bool = True,
    ) -> int:

        self._validate_status(status)

        return self.count_documents(
            product_id,
            status=status,
            active_only=active_only,
        )

    def count_by_version(
        self,
        product_id: UUID,
        document_version: str,
        active_only: bool = False,
    ) -> int:

        document_version = self._normalize_filter(
            document_version,
            "Document version",
            100,
        )

        return self.count_documents(
            product_id,
            document_version=document_version,
            active_only=active_only,
        )

    def count_search_results(
        self,
        product_id: UUID,
        search: str,
        active_only: bool = True,
    ) -> int:

        search = self._normalize_filter(
            search,
            "Search",
            255,
        )

        return self.count_documents(
            product_id,
            search=search,
            active_only=active_only,
        )

    # =====================================================
    # DOCUMENT SUMMARY
    # =====================================================

    def get_document_summary(
        self,
        product_id: UUID | None = None,
    ) -> dict[str, int]:

        statement = (
            select(
                func.count(
                    OEMDocument.id
                ).label("total_documents"),

                func.count(
                    OEMDocument.id
                ).filter(
                    OEMDocument.is_active.is_(True)
                ).label("active_documents"),

                func.count(
                    OEMDocument.id
                ).filter(
                    OEMDocument.is_active.is_(False)
                ).label("inactive_documents"),

                func.count(
                    OEMDocument.id
                ).filter(
                    OEMDocument.status == "uploaded"
                ).label("uploaded_documents"),

                func.count(
                    OEMDocument.id
                ).filter(
                    OEMDocument.status == "processing"
                ).label("processing_documents"),

                func.count(
                    OEMDocument.id
                ).filter(
                    OEMDocument.status == "processed"
                ).label("processed_documents"),

                func.count(
                    OEMDocument.id
                ).filter(
                    OEMDocument.status == "failed"
                ).label("failed_documents"),

                func.coalesce(
                    func.sum(OEMDocument.file_size),
                    0,
                ).label("total_file_size"),
            )
            .select_from(OEMDocument)
        )

        if product_id is not None:

            statement = statement.where(
                OEMDocument.product_id == product_id
            )

        result = self.session.execute(
            statement
        ).mappings().one()

        return {
            key: int(value)
            for key, value in result.items()
        }

    # =====================================================
    # AI PROCESSING ELIGIBILITY
    # =====================================================

    def get_pending_documents(
        self,
        limit: int = 100,
    ) -> list[OEMDocument]:

        self._validate_pagination(0, limit)

        statement = (
            select(OEMDocument)
            .join(
                OEMProduct,
                OEMDocument.product_id == OEMProduct.id,
            )
            .where(
                OEMDocument.status == "uploaded",
                OEMDocument.is_active.is_(True),
                OEMProduct.is_active.is_(True),
            )
            .order_by(
                OEMDocument.uploaded_at.asc(),
                OEMDocument.id,
            )
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_processed_documents(
        self,
        product_id: UUID,
        offset: int = 0,
        limit: int = 100,
    ) -> list[OEMDocument]:

        self._validate_pagination(offset, limit)

        statement = (
            select(OEMDocument)
            .join(
                OEMProduct,
                OEMDocument.product_id == OEMProduct.id,
            )
            .where(
                OEMDocument.product_id == product_id,
                OEMDocument.status == "processed",
                OEMDocument.is_active.is_(True),
                OEMProduct.is_active.is_(True),
            )
            .order_by(
                OEMDocument.uploaded_at.desc(),
                OEMDocument.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    # =====================================================
    # PROCESSING STATUS MANAGEMENT
    # =====================================================

    def update_status(
        self,
        document_id: UUID,
        status: str,
        error_message: str | None = None,
    ) -> OEMDocument | None:

        self._validate_status(status)

        if status == "failed":

            if (
                not isinstance(error_message, str)
                or not error_message.strip()
            ):
                raise ValueError(
                    "An error message is required "
                    "for failed documents."
                )

        elif error_message is not None:

            raise ValueError(
                "Error messages are only allowed "
                "for failed documents."
            )

        document = self.get_for_update(document_id)

        if document is None:
            return None

        document.status = status
        document.error_message = error_message

        if status == "processed":

            document.processed_at = datetime.now(
                timezone.utc
            )

        else:

            document.processed_at = None

        self.session.flush()

        return document

    # =====================================================
    # DOCUMENT LIFECYCLE MANAGEMENT
    # =====================================================

    def set_active_status(
        self,
        document_id: UUID,
        is_active: bool,
    ) -> OEMDocument | None:

        if type(is_active) is not bool:

            raise ValueError(
                "Active status must be a boolean."
            )

        document = self.get_for_update(document_id)

        if document is None:
            return None

        if document.is_active != is_active:

            document.is_active = is_active

            self.session.flush()

        return document
