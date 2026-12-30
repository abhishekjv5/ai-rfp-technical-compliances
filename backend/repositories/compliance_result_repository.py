
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.models.compliance_result import ComplianceResult
from backend.models.requirement import Requirement
from backend.models.rfp_document import RFPDocument
from backend.repositories.base_repository import BaseRepository


class ComplianceResultRepository(
    BaseRepository[ComplianceResult]
):
    """
    Repository for managing technical compliance
    results and human review decisions.
    """

    VALID_COMPLIANCE_STATUSES = {
        "compliant",
        "non_compliant",
        "partially_compliant",
        "missing_evidence"
    }

    VALID_REVIEW_STATUSES = {
        "pending",
        "approved",
        "overridden"
    }

    def __init__(self, session: Session) -> None:
        super().__init__(ComplianceResult, session)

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

    @staticmethod
    def _final_status_expression():

        return func.coalesce(
            ComplianceResult.override_status,
            ComplianceResult.ai_status
        )

    def add_many(
        self,
        results: list[ComplianceResult]
    ) -> list[ComplianceResult]:

        if not results:
            return []

        self.session.add_all(results)
        self.session.flush()

        return results

    def get_by_run(
        self,
        run_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceResult]:

        self._validate_pagination(offset, limit)

        statement = (
            select(ComplianceResult)
            .join(
                Requirement,
                ComplianceResult.requirement_id == Requirement.id
            )
            .join(
                RFPDocument,
                Requirement.rfp_document_id == RFPDocument.id
            )
            .where(
                ComplianceResult.analysis_run_id == run_id
            )
            .order_by(
                RFPDocument.uploaded_at,
                RFPDocument.id,
                Requirement.page_number.asc().nulls_last(),
                Requirement.requirement_number,
                ComplianceResult.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_run_and_requirement(
        self,
        run_id: UUID,
        requirement_id: UUID
    ) -> ComplianceResult | None:

        statement = (
            select(ComplianceResult)
            .where(
                ComplianceResult.analysis_run_id == run_id,
                ComplianceResult.requirement_id == requirement_id
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def get_by_ai_status(
        self,
        run_id: UUID,
        status: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceResult]:

        self._validate_pagination(offset, limit)

        if status not in self.VALID_COMPLIANCE_STATUSES:
            raise ValueError("Invalid compliance status.")

        statement = (
            select(ComplianceResult)
            .where(
                ComplianceResult.analysis_run_id == run_id,
                ComplianceResult.ai_status == status
            )
            .order_by(
                ComplianceResult.created_at,
                ComplianceResult.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_final_status(
        self,
        run_id: UUID,
        status: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceResult]:

        self._validate_pagination(offset, limit)

        if status not in self.VALID_COMPLIANCE_STATUSES:
            raise ValueError("Invalid compliance status.")

        final_status = self._final_status_expression()

        statement = (
            select(ComplianceResult)
            .where(
                ComplianceResult.analysis_run_id == run_id,
                final_status == status
            )
            .order_by(
                ComplianceResult.created_at,
                ComplianceResult.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_review_status(
        self,
        run_id: UUID,
        review_status: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceResult]:

        self._validate_pagination(offset, limit)

        if review_status not in self.VALID_REVIEW_STATUSES:
            raise ValueError("Invalid review status.")

        statement = (
            select(ComplianceResult)
            .where(
                ComplianceResult.analysis_run_id == run_id,
                ComplianceResult.review_status == review_status
            )
            .order_by(
                ComplianceResult.created_at,
                ComplianceResult.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_low_confidence_results(
        self,
        run_id: UUID,
        threshold: float = 0.7,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceResult]:

        self._validate_pagination(offset, limit)

        if not 0 <= threshold <= 1:
            raise ValueError(
                "Confidence threshold must be between 0 and 1."
            )

        statement = (
            select(ComplianceResult)
            .where(
                ComplianceResult.analysis_run_id == run_id,
                ComplianceResult.confidence_score.is_not(None),
                ComplianceResult.confidence_score < threshold,
                ComplianceResult.review_status == "pending"
            )
            .order_by(
                ComplianceResult.confidence_score.asc(),
                ComplianceResult.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count_by_run(
        self,
        run_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(ComplianceResult)
            .where(
                ComplianceResult.analysis_run_id == run_id
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def get_compliance_summary(
        self,
        run_id: UUID,
        use_final_status: bool = True
    ) -> dict[str, int]:

        if use_final_status:
            status_expression = self._final_status_expression()
        else:
            status_expression = ComplianceResult.ai_status

        statement = (
            select(
                status_expression,
                func.count(ComplianceResult.id)
            )
            .where(
                ComplianceResult.analysis_run_id == run_id
            )
            .group_by(status_expression)
        )

        summary = {
            "compliant": 0,
            "non_compliant": 0,
            "partially_compliant": 0,
            "missing_evidence": 0
        }

        for status, count in self.session.execute(statement):
            summary[status] = count

        return summary

    def get_review_summary(
        self,
        run_id: UUID
    ) -> dict[str, int]:

        statement = (
            select(
                ComplianceResult.review_status,
                func.count(ComplianceResult.id)
            )
            .where(
                ComplianceResult.analysis_run_id == run_id
            )
            .group_by(ComplianceResult.review_status)
        )

        summary = {
            "pending": 0,
            "approved": 0,
            "overridden": 0
        }

        for status, count in self.session.execute(statement):
            summary[status] = count

        return summary

    def _get_for_update(
        self,
        result_id: UUID
    ) -> ComplianceResult | None:

        statement = (
            select(ComplianceResult)
            .where(
                ComplianceResult.id == result_id
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def approve_result(
        self,
        result_id: UUID,
        review_notes: str | None = None
    ) -> ComplianceResult | None:

        result = self._get_for_update(result_id)

        if result is None:
            return None

        if result.review_status != "pending":
            raise ValueError(
                "Only pending results can be approved."
            )

        result.review_status = "approved"
        result.override_status = None
        result.review_notes = review_notes
        result.reviewed_at = datetime.now(timezone.utc)

        self.session.flush()

        return result

    def override_result(
        self,
        result_id: UUID,
        override_status: str,
        review_notes: str
    ) -> ComplianceResult | None:

        if override_status not in self.VALID_COMPLIANCE_STATUSES:
            raise ValueError("Invalid override status.")

        if not review_notes.strip():
            raise ValueError(
                "Review notes are required for an override."
            )

        result = self._get_for_update(result_id)

        if result is None:
            return None

        if result.review_status != "pending":
            raise ValueError(
                "Only pending results can be overridden."
            )

        if override_status == result.ai_status:
            raise ValueError(
                "Override status must differ from the AI status. "
                "Use approve_result() instead."
            )

        result.review_status = "overridden"
        result.override_status = override_status
        result.review_notes = review_notes.strip()
        result.reviewed_at = datetime.now(timezone.utc)

        self.session.flush()

        return result

    def reset_review(
        self,
        result_id: UUID
    ) -> ComplianceResult | None:

        result = self._get_for_update(result_id)

        if result is None:
            return None

        result.review_status = "pending"
        result.override_status = None
        result.review_notes = None
        result.reviewed_at = None

        self.session.flush()

        return result
