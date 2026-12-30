
from uuid import UUID

from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session

from backend.models.requirement import Requirement
from backend.models.rfp_document import RFPDocument
from backend.repositories.base_repository import BaseRepository


class RequirementRepository(BaseRepository[Requirement]):
    """
    Repository for managing extracted customer
    technical requirements.
    """

    VALID_PRIORITIES = {
        "mandatory",
        "preferred",
        "optional",
        "unspecified"
    }

    VALID_REVIEW_STATUSES = {
        "pending",
        "approved",
        "rejected"
    }

    def __init__(self, session: Session) -> None:
        super().__init__(Requirement, session)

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

    def add_many(
        self,
        requirements: list[Requirement]
    ) -> list[Requirement]:

        if not requirements:
            return []

        self.session.add_all(requirements)
        self.session.flush()

        return requirements

    def get_by_document(
        self,
        document_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[Requirement]:

        self._validate_pagination(offset, limit)

        statement = (
            select(Requirement)
            .where(
                Requirement.rfp_document_id == document_id
            )
            .order_by(
                Requirement.page_number.asc().nulls_last(),
                Requirement.requirement_number,
                Requirement.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_project(
        self,
        project_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[Requirement]:

        self._validate_pagination(offset, limit)

        statement = (
            select(Requirement)
            .join(
                RFPDocument,
                Requirement.rfp_document_id == RFPDocument.id
            )
            .where(
                RFPDocument.project_id == project_id
            )
            .order_by(
                RFPDocument.uploaded_at,
                RFPDocument.id,
                Requirement.page_number.asc().nulls_last(),
                Requirement.requirement_number,
                Requirement.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_requirement_number(
        self,
        document_id: UUID,
        requirement_number: str
    ) -> Requirement | None:

        statement = (
            select(Requirement)
            .where(
                Requirement.rfp_document_id == document_id,
                Requirement.requirement_number
                == requirement_number.strip()
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def get_by_category(
        self,
        document_id: UUID,
        category: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[Requirement]:

        self._validate_pagination(offset, limit)

        statement = (
            select(Requirement)
            .where(
                Requirement.rfp_document_id == document_id,
                func.lower(Requirement.category)
                == category.strip().lower()
            )
            .order_by(
                Requirement.requirement_number,
                Requirement.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_priority(
        self,
        document_id: UUID,
        priority: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[Requirement]:

        self._validate_pagination(offset, limit)

        if priority not in self.VALID_PRIORITIES:
            raise ValueError("Invalid requirement priority.")

        statement = (
            select(Requirement)
            .where(
                Requirement.rfp_document_id == document_id,
                Requirement.priority == priority
            )
            .order_by(
                Requirement.requirement_number,
                Requirement.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_review_status(
        self,
        document_id: UUID,
        review_status: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[Requirement]:

        self._validate_pagination(offset, limit)

        if review_status not in self.VALID_REVIEW_STATUSES:
            raise ValueError("Invalid review status.")

        statement = (
            select(Requirement)
            .where(
                Requirement.rfp_document_id == document_id,
                Requirement.review_status == review_status
            )
            .order_by(
                Requirement.requirement_number,
                Requirement.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_approved_requirements(
        self,
        project_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[Requirement]:

        self._validate_pagination(offset, limit)

        statement = (
            select(Requirement)
            .join(
                RFPDocument,
                Requirement.rfp_document_id == RFPDocument.id
            )
            .where(
                RFPDocument.project_id == project_id,
                RFPDocument.status == "processed",
                Requirement.review_status == "approved"
            )
            .order_by(
                RFPDocument.uploaded_at,
                RFPDocument.id,
                Requirement.page_number.asc().nulls_last(),
                Requirement.requirement_number,
                Requirement.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count_by_document(
        self,
        document_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(Requirement)
            .where(
                Requirement.rfp_document_id == document_id
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def count_by_project(
        self,
        project_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(Requirement)
            .join(
                RFPDocument,
                Requirement.rfp_document_id == RFPDocument.id
            )
            .where(
                RFPDocument.project_id == project_id
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def get_priority_summary(
        self,
        project_id: UUID
    ) -> dict[str, int]:

        statement = (
            select(
                Requirement.priority,
                func.count(Requirement.id)
            )
            .join(
                RFPDocument,
                Requirement.rfp_document_id == RFPDocument.id
            )
            .where(
                RFPDocument.project_id == project_id
            )
            .group_by(Requirement.priority)
        )

        summary = {
            "mandatory": 0,
            "preferred": 0,
            "optional": 0,
            "unspecified": 0
        }

        for priority, count in self.session.execute(statement):
            summary[priority] = count

        return summary

    def search(
        self,
        project_id: UUID,
        keyword: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[Requirement]:

        self._validate_pagination(offset, limit)

        keyword = keyword.strip()

        if not keyword:
            raise ValueError(
                "Search keyword cannot be empty."
            )

        statement = (
            select(Requirement)
            .join(
                RFPDocument,
                Requirement.rfp_document_id == RFPDocument.id
            )
            .where(
                RFPDocument.project_id == project_id,
                or_(
                    Requirement.requirement_number.icontains(
                        keyword, autoescape=True
                    ),
                    Requirement.requirement_text.icontains(
                        keyword, autoescape=True
                    ),
                    Requirement.original_text.icontains(
                        keyword, autoescape=True
                    ),
                    Requirement.category.icontains(
                        keyword, autoescape=True
                    ),
                    Requirement.subcategory.icontains(
                        keyword, autoescape=True
                    )
                )
            )
            .order_by(
                RFPDocument.id,
                Requirement.requirement_number,
                Requirement.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def update_review_status(
        self,
        requirement_id: UUID,
        review_status: str,
        review_notes: str | None = None
    ) -> Requirement | None:

        if review_status not in self.VALID_REVIEW_STATUSES:
            raise ValueError("Invalid review status.")

        if review_status == "rejected":
            if not review_notes or not review_notes.strip():
                raise ValueError(
                    "Review notes are required when "
                    "rejecting a requirement."
                )

        requirement = self.get_by_id(requirement_id)

        if requirement is None:
            return None

        requirement.review_status = review_status
        requirement.review_notes = review_notes

        self.session.flush()

        return requirement
