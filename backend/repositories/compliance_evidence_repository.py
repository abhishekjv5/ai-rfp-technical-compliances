
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.models.compliance_evidence import ComplianceEvidence
from backend.models.compliance_result import ComplianceResult
from backend.models.document_chunk import DocumentChunk
from backend.models.oem_document import OEMDocument
from backend.models.analysis_run import AnalysisRun
from backend.repositories.base_repository import BaseRepository


class ComplianceEvidenceRepository(
    BaseRepository[ComplianceEvidence]
):
    """
    Repository for managing technical compliance
    evidence and document source traceability.
    """

    VALID_EVIDENCE_TYPES = {
        "supporting",
        "contradicting",
        "contextual"
    }

    def __init__(self, session: Session) -> None:
        super().__init__(ComplianceEvidence, session)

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

    def _validate_evidence(
        self,
        evidence: ComplianceEvidence
    ) -> None:

        if evidence.evidence_type not in self.VALID_EVIDENCE_TYPES:
            raise ValueError("Invalid evidence type.")

        if evidence.evidence_rank < 1:
            raise ValueError(
                "Evidence rank must be greater than zero."
            )

        if not evidence.evidence_text.strip():
            raise ValueError(
                "Evidence text cannot be empty."
            )

        if evidence.similarity_score is not None:
            if not -1 <= evidence.similarity_score <= 1:
                raise ValueError(
                    "Similarity score must be between -1 and 1."
                )

        if evidence.page_number is not None:
            if evidence.page_number < 1:
                raise ValueError(
                    "Page number must be greater than zero."
                )

        if not isinstance(evidence.source_snapshot, dict):
            raise ValueError(
                "Source snapshot must be a dictionary."
            )

        if not evidence.source_snapshot:
            raise ValueError(
                "Source snapshot cannot be empty."
            )

        result_statement = (
            select(AnalysisRun.product_id)
            .join(
                ComplianceResult,
                ComplianceResult.analysis_run_id == AnalysisRun.id
            )
            .where(
                ComplianceResult.id
                == evidence.compliance_result_id
            )
        )

        result_product_id = self.session.execute(
            result_statement
        ).scalar_one_or_none()

        if result_product_id is None:
            raise ValueError(
                "Associated compliance result does not exist."
            )

        chunk_statement = (
            select(
                OEMDocument.product_id,
                DocumentChunk.chunk_text
            )
            .join(
                DocumentChunk,
                DocumentChunk.oem_document_id == OEMDocument.id
            )
            .where(
                DocumentChunk.id == evidence.document_chunk_id
            )
        )

        chunk_record = self.session.execute(
            chunk_statement
        ).one_or_none()

        if chunk_record is None:
            raise ValueError(
                "Associated document chunk does not exist."
            )

        chunk_product_id, chunk_text = chunk_record

        if result_product_id != chunk_product_id:
            raise ValueError(
                "Evidence belongs to a different OEM product."
            )

        if evidence.evidence_text not in chunk_text:
            raise ValueError(
                "Evidence text was not found in the source chunk."
            )

    def add(
        self,
        instance: ComplianceEvidence
    ) -> ComplianceEvidence:

        self._validate_evidence(instance)

        return super().add(instance)

    def add_many(
        self,
        evidence_records: list[ComplianceEvidence]
    ) -> list[ComplianceEvidence]:

        if not evidence_records:
            return []

        for evidence in evidence_records:
            self._validate_evidence(evidence)

        self.session.add_all(evidence_records)
        self.session.flush()

        return evidence_records

    def get_by_result(
        self,
        result_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceEvidence]:

        self._validate_pagination(offset, limit)

        statement = (
            select(ComplianceEvidence)
            .where(
                ComplianceEvidence.compliance_result_id
                == result_id
            )
            .order_by(
                ComplianceEvidence.evidence_rank,
                ComplianceEvidence.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_chunk(
        self,
        chunk_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceEvidence]:

        self._validate_pagination(offset, limit)

        statement = (
            select(ComplianceEvidence)
            .where(
                ComplianceEvidence.document_chunk_id
                == chunk_id
            )
            .order_by(
                ComplianceEvidence.created_at.desc(),
                ComplianceEvidence.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_run(
        self,
        run_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceEvidence]:

        self._validate_pagination(offset, limit)

        statement = (
            select(ComplianceEvidence)
            .join(
                ComplianceResult,
                ComplianceEvidence.compliance_result_id
                == ComplianceResult.id
            )
            .where(
                ComplianceResult.analysis_run_id == run_id
            )
            .order_by(
                ComplianceResult.created_at,
                ComplianceResult.id,
                ComplianceEvidence.evidence_rank,
                ComplianceEvidence.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_type(
        self,
        result_id: UUID,
        evidence_type: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceEvidence]:

        self._validate_pagination(offset, limit)

        if evidence_type not in self.VALID_EVIDENCE_TYPES:
            raise ValueError("Invalid evidence type.")

        statement = (
            select(ComplianceEvidence)
            .where(
                ComplianceEvidence.compliance_result_id
                == result_id,
                ComplianceEvidence.evidence_type
                == evidence_type
            )
            .order_by(
                ComplianceEvidence.evidence_rank,
                ComplianceEvidence.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_rank(
        self,
        result_id: UUID,
        evidence_rank: int
    ) -> ComplianceEvidence | None:

        if evidence_rank < 1:
            raise ValueError(
                "Evidence rank must be greater than zero."
            )

        statement = (
            select(ComplianceEvidence)
            .where(
                ComplianceEvidence.compliance_result_id
                == result_id,
                ComplianceEvidence.evidence_rank
                == evidence_rank
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def get_top_evidence(
        self,
        result_id: UUID,
        limit: int = 5
    ) -> list[ComplianceEvidence]:

        return self.get_by_result(
            result_id=result_id,
            offset=0,
            limit=limit
        )

    def get_by_document(
        self,
        document_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceEvidence]:

        self._validate_pagination(offset, limit)

        statement = (
            select(ComplianceEvidence)
            .join(
                DocumentChunk,
                ComplianceEvidence.document_chunk_id
                == DocumentChunk.id
            )
            .where(
                DocumentChunk.oem_document_id == document_id
            )
            .order_by(
                ComplianceEvidence.created_at.desc(),
                ComplianceEvidence.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count_by_result(
        self,
        result_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(ComplianceEvidence)
            .where(
                ComplianceEvidence.compliance_result_id
                == result_id
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def count_by_run(
        self,
        run_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(ComplianceEvidence)
            .join(
                ComplianceResult,
                ComplianceEvidence.compliance_result_id
                == ComplianceResult.id
            )
            .where(
                ComplianceResult.analysis_run_id == run_id
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def get_evidence_summary(
        self,
        run_id: UUID
    ) -> dict[str, int]:

        statement = (
            select(
                ComplianceEvidence.evidence_type,
                func.count(ComplianceEvidence.id)
            )
            .join(
                ComplianceResult,
                ComplianceEvidence.compliance_result_id
                == ComplianceResult.id
            )
            .where(
                ComplianceResult.analysis_run_id == run_id
            )
            .group_by(
                ComplianceEvidence.evidence_type
            )
        )

        summary = {
            "supporting": 0,
            "contradicting": 0,
            "contextual": 0
        }

        for evidence_type, count in self.session.execute(statement):
            summary[evidence_type] = count

        return summary

    def get_results_without_evidence(
        self,
        run_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[ComplianceResult]:

        self._validate_pagination(offset, limit)

        evidence_exists = (
            select(ComplianceEvidence.id)
            .where(
                ComplianceEvidence.compliance_result_id
                == ComplianceResult.id
            )
            .exists()
        )

        statement = (
            select(ComplianceResult)
            .where(
                ComplianceResult.analysis_run_id == run_id,
                ~evidence_exists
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
