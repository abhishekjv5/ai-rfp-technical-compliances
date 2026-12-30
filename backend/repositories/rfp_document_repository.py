
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.models.rfp_document import RFPDocument
from backend.repositories.base_repository import BaseRepository


class RFPDocumentRepository(BaseRepository[RFPDocument]):
    """
    Repository for managing customer RFP documents.
    """

    VALID_STATUSES = {
        "uploaded",
        "processing",
        "processed",
        "failed"
    }

    def __init__(self, session: Session) -> None:
        super().__init__(RFPDocument, session)

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int
    ) -> None:

        if offset < 0:
            raise ValueError("Offset cannot be negative.")

        if not 1 <= limit <= 1000:
            raise ValueError(
                "Limit must be between 1 and 1000."
            )

    def get_by_project(
        self,
        project_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[RFPDocument]:

        self._validate_pagination(offset, limit)

        statement = (
            select(RFPDocument)
            .where(
                RFPDocument.project_id == project_id
            )
            .order_by(
                RFPDocument.uploaded_at.desc(),
                RFPDocument.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_file_hash(
        self,
        project_id: UUID,
        file_hash: str
    ) -> RFPDocument | None:

        statement = (
            select(RFPDocument)
            .where(
                RFPDocument.project_id == project_id,
                RFPDocument.file_hash == file_hash
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def get_by_status(
        self,
        project_id: UUID,
        status: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[RFPDocument]:

        self._validate_pagination(offset, limit)

        if status not in self.VALID_STATUSES:
            raise ValueError("Invalid document status.")

        statement = (
            select(RFPDocument)
            .where(
                RFPDocument.project_id == project_id,
                RFPDocument.status == status
            )
            .order_by(
                RFPDocument.uploaded_at.desc(),
                RFPDocument.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count_by_project(
        self,
        project_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(RFPDocument)
            .where(
                RFPDocument.project_id == project_id
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def update_status(
        self,
        document_id: UUID,
        status: str,
        error_message: str | None = None
    ) -> RFPDocument | None:

        if status not in self.VALID_STATUSES:
            raise ValueError("Invalid document status.")

        if status == "failed":
            if not error_message or not error_message.strip():
                raise ValueError(
                    "An error message is required for failed documents."
                )
        elif error_message is not None:
            raise ValueError(
                "Error messages are only allowed for failed documents."
            )

        document = self.get_by_id(document_id)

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

    def get_pending_documents(
        self,
        limit: int = 100
    ) -> list[RFPDocument]:

        self._validate_pagination(0, limit)

        statement = (
            select(RFPDocument)
            .where(
                RFPDocument.status == "uploaded"
            )
            .order_by(
                RFPDocument.uploaded_at.asc(),
                RFPDocument.id
            )
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )


    
    # ==================================================
    # Retrieve document with row-level lock
    # ==================================================

    def get_for_update(
        self,
        document_id: UUID,
    ) -> RFPDocument | None:

        statement = (
            select(RFPDocument)
            .where(
                RFPDocument.id == document_id
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        return self.session.execute(
            statement
        ).scalar_one_or_none()

    # ==================================================
    # Count documents by project and status
    # ==================================================

    def count_by_status(
        self,
        project_id: UUID,
        status: str,
    ) -> int:

        valid_statuses = {
            "uploaded",
            "processing",
            "processed",
            "failed",
        }

        if status not in valid_statuses:

            raise ValueError(
                "Invalid RFP document status."
            )

        statement = (
            select(func.count())
            .select_from(RFPDocument)
            .where(
                RFPDocument.project_id == project_id,
                RFPDocument.status == status,
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    # ==================================================
    # Project-specific document status summary
    # ==================================================

    def get_status_summary(
        self,
        project_id: UUID,
    ) -> dict[str, int]:

        summary = {
            "uploaded": 0,
            "processing": 0,
            "processed": 0,
            "failed": 0,
        }

        statement = (
            select(
                RFPDocument.status,
                func.count(RFPDocument.id),
            )
            .where(
                RFPDocument.project_id == project_id
            )
            .group_by(
                RFPDocument.status
            )
        )

        rows = self.session.execute(
            statement
        ).all()

        for status, count in rows:

            summary[status] = count

        return summary

    
