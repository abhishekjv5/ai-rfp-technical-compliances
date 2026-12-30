
import hashlib
from uuid import uuid4

import pytest

from backend.models import (
    Project,
    RFPDocument,
    Requirement,
    OEMProduct,
    OEMDocument,
    DocumentChunk,
    AnalysisRun,
    ComplianceResult,
    ComplianceEvidence,
)

from backend.repositories import (
    ProjectRepository,
    RFPDocumentRepository,
    RequirementRepository,
    OEMProductRepository,
    OEMDocumentRepository,
    DocumentChunkRepository,
    AnalysisRunRepository,
    ComplianceResultRepository,
    ComplianceEvidenceRepository,
)


pytestmark = pytest.mark.integration

EMBEDDING_MODEL = "synthetic-workflow-model-v1"


def create_hash():

    return hashlib.sha256(
        uuid4().bytes
    ).hexdigest()


def create_vector(position):

    vector = [0.0] * 1536
    vector[position] = 1.0

    return vector


def test_complete_application_workflow(db_session):

    # --------------------------------------------------
    # STEP 1: Initialize repositories
    # --------------------------------------------------

    project_repo = ProjectRepository(db_session)

    rfp_repo = RFPDocumentRepository(db_session)

    requirement_repo = RequirementRepository(db_session)

    product_repo = OEMProductRepository(db_session)

    document_repo = OEMDocumentRepository(db_session)

    chunk_repo = DocumentChunkRepository(db_session)

    analysis_repo = AnalysisRunRepository(db_session)

    result_repo = ComplianceResultRepository(db_session)

    evidence_repo = ComplianceEvidenceRepository(
        db_session
    )

    # --------------------------------------------------
    # STEP 2: Create customer project
    # --------------------------------------------------

    project = project_repo.add(
        Project(
            name="Enterprise Storage Procurement",
            customer_name="Enterprise Bank",
            rfp_reference=f"RFP-{uuid4().hex[:12]}",
            description=(
                "Enterprise storage infrastructure "
                "technical compliance evaluation"
            ),
        )
    )

    project_repo.update_status(
        project.id,
        "in_progress",
    )

    assert project.id is not None
    assert project.status == "in_progress"

    # --------------------------------------------------
    # STEP 3: Register customer RFP
    # --------------------------------------------------

    rfp_document = rfp_repo.add(
        RFPDocument(
            project_id=project.id,
            file_name="enterprise_storage_rfp.pdf",
            file_path=(
                "uploads/rfp/enterprise_storage_rfp.pdf"
            ),
            file_type="pdf",
            file_size=102400,
            file_hash=create_hash(),
        )
    )

    rfp_repo.update_status(
        rfp_document.id,
        "processing",
    )

    assert rfp_document.status == "processing"

    # --------------------------------------------------
    # STEP 4: Store extracted requirements
    # --------------------------------------------------

    requirement_data = [
        (
            "REQ-001",
            "Minimum 500 TB usable storage",
            "Storage",
        ),
        (
            "REQ-002",
            "Minimum 25 GbE connectivity",
            "Networking",
        ),
        (
            "REQ-003",
            "Dual controllers with automatic failover",
            "Availability",
        ),
        (
            "REQ-004",
            "Five-year warranty",
            "Support",
        ),
    ]

    requirements = requirement_repo.add_many([
        Requirement(
            rfp_document_id=rfp_document.id,
            requirement_number=number,
            requirement_text=text,
            original_text=text,
            category=category,
            priority="mandatory",
            page_number=5,
            review_status="pending",
        )
        for number, text, category
        in requirement_data
    ])

    assert len(requirements) == 4

    assert requirement_repo.count_by_project(
        project.id
    ) == 4

    rfp_repo.update_status(
        rfp_document.id,
        "processed",
    )

    # --------------------------------------------------
    # STEP 5: Approve requirements
    # --------------------------------------------------

    for requirement in requirements:

        requirement_repo.update_review_status(
            requirement.id,
            "approved",
            review_notes="Verified customer requirement",
        )

    approved_requirements = (
        requirement_repo.get_approved_requirements(
            project.id
        )
    )

    assert len(approved_requirements) == 4

    # --------------------------------------------------
    # STEP 6: Register OEM product
    # --------------------------------------------------

    product = product_repo.add(
        OEMProduct(
            manufacturer="Test Storage Manufacturer",
            model_name=f"X1000-{uuid4().hex[:8]}",
            product_family="Enterprise Storage",
            category="Storage",
        )
    )

    assert product.id is not None
    assert product.is_active is True

    # --------------------------------------------------
    # STEP 7: Register OEM datasheet
    # --------------------------------------------------

    oem_document = document_repo.add(
        OEMDocument(
            product_id=product.id,
            file_name="x1000_datasheet.pdf",
            file_path="uploads/oem/x1000_datasheet.pdf",
            file_type="pdf",
            file_size=204800,
            file_hash=create_hash(),
            document_type="datasheet",
            document_version="1.0",
        )
    )

    document_repo.update_status(
        oem_document.id,
        "processing",
    )

    # --------------------------------------------------
    # STEP 8: Store parsed document chunks
    # --------------------------------------------------

    chunk_texts = [
        "The system supports 600 TB usable storage capacity.",
        "The system supports 10 GbE network connectivity.",
        "The system includes dual storage controllers.",
    ]

    chunks = chunk_repo.add_many([
        DocumentChunk(
            oem_document_id=oem_document.id,
            chunk_index=index,
            chunk_text=text,
            token_count=len(text.split()),
            page_number=index + 10,
            section_reference="Technical Specifications",
            source_reference={
                "page": index + 10,
            },
        )
        for index, text in enumerate(chunk_texts)
    ])

    assert len(chunks) == 3

    assert chunk_repo.count_unembedded_chunks(
        oem_document.id
    ) == 3

    # --------------------------------------------------
    # STEP 9: Store synthetic embeddings
    # --------------------------------------------------

    for index, chunk in enumerate(chunks):

        chunk_repo.update_embedding(
            chunk.id,
            embedding=create_vector(index),
            embedding_model=EMBEDDING_MODEL,
        )

    assert chunk_repo.count_unembedded_chunks(
        oem_document.id
    ) == 0

    document_repo.update_status(
        oem_document.id,
        "processed",
    )

    assert oem_document.status == "processed"

    # --------------------------------------------------
    # STEP 10: Create and start analysis
    # --------------------------------------------------

    analysis_run = analysis_repo.add(
        AnalysisRun(
            project_id=project.id,
            product_id=product.id,
            run_name="Enterprise Storage Evaluation",
            ai_provider="synthetic",
            ai_model="workflow-test-model",
            embedding_model=EMBEDDING_MODEL,
            analysis_config={
                "test_mode": True,
                "approved_requirements_only": True,
            },
        )
    )

    analysis_repo.start_run(
        analysis_run.id,
        total_requirements=len(approved_requirements),
    )

    assert analysis_run.status == "running"
    assert analysis_run.total_requirements == 4

    # --------------------------------------------------
    # STEP 11: Simulated AI compliance decisions
    # --------------------------------------------------

    decisions = {
        "REQ-001": {
            "status": "compliant",
            "offered": "600 TB",
            "justification": (
                "Offered capacity exceeds the minimum "
                "500 TB requirement."
            ),
            "deviation": None,
            "confidence": 0.98,
            "chunk_index": 0,
            "evidence_type": "supporting",
        },
        "REQ-002": {
            "status": "non_compliant",
            "offered": "10 GbE",
            "justification": (
                "Offered network speed is below "
                "the required 25 GbE."
            ),
            "deviation": "15 GbE below requirement",
            "confidence": 0.97,
            "chunk_index": 1,
            "evidence_type": "contradicting",
        },
        "REQ-003": {
            "status": "partially_compliant",
            "offered": "Dual storage controllers",
            "justification": (
                "Dual controllers are documented, "
                "but automatic failover is not confirmed."
            ),
            "deviation": "Automatic failover unconfirmed",
            "confidence": 0.65,
            "chunk_index": 2,
            "evidence_type": "supporting",
        },
        "REQ-004": {
            "status": "missing_evidence",
            "offered": None,
            "justification": (
                "No warranty specification was found."
            ),
            "deviation": "Warranty information unavailable",
            "confidence": 0.30,
            "chunk_index": None,
            "evidence_type": None,
        },
    }

    # --------------------------------------------------
    # STEP 12: Process each requirement
    # --------------------------------------------------

    processed_count = 0
    saved_results = {}

    for requirement in approved_requirements:

        decision = decisions[
            requirement.requirement_number
        ]

        retrieved_chunk = None
        similarity = None

        # Retrieve relevant technical evidence.

        if decision["chunk_index"] is not None:

            matches = chunk_repo.semantic_search(
                product_id=product.id,
                query_embedding=create_vector(
                    decision["chunk_index"]
                ),
                embedding_model=EMBEDDING_MODEL,
                limit=1,
                min_similarity=0.90,
            )

            assert len(matches) == 1

            retrieved_chunk, similarity = matches[0]

            assert (
                retrieved_chunk.chunk_index
                == decision["chunk_index"]
            )

            assert similarity == pytest.approx(1.0)

        else:

            # An unrelated synthetic vector represents
            # a requirement with no matching evidence.

            matches = chunk_repo.semantic_search(
                product_id=product.id,
                query_embedding=create_vector(3),
                embedding_model=EMBEDDING_MODEL,
                limit=1,
                min_similarity=0.90,
            )

            assert matches == []

        # Store compliance decision.

        result = result_repo.add(
            ComplianceResult(
                analysis_run_id=analysis_run.id,
                requirement_id=requirement.id,
                requirement_snapshot={
                    "requirement_number": (
                        requirement.requirement_number
                    ),
                    "requirement_text": (
                        requirement.requirement_text
                    ),
                    "priority": requirement.priority,
                },
                ai_status=decision["status"],
                offered_specification=decision["offered"],
                justification=decision["justification"],
                deviation=decision["deviation"],
                confidence_score=decision["confidence"],
            )
        )

        saved_results[
            requirement.requirement_number
        ] = result

        # Attach evidence when available.

        if retrieved_chunk is not None:

            evidence_repo.add(
                ComplianceEvidence(
                    compliance_result_id=result.id,
                    document_chunk_id=retrieved_chunk.id,
                    evidence_text=(
                        retrieved_chunk.chunk_text
                    ),
                    evidence_type=decision["evidence_type"],
                    evidence_rank=1,
                    similarity_score=similarity,
                    page_number=retrieved_chunk.page_number,
                    section_reference=(
                        retrieved_chunk.section_reference
                    ),
                    source_snapshot={
                        "file_name": oem_document.file_name,
                        "file_hash": oem_document.file_hash,
                        "document_version": (
                            oem_document.document_version
                        ),
                        "page_number": (
                            retrieved_chunk.page_number
                        ),
                    },
                    explanation=decision["justification"],
                )
            )

        # Update analysis progress.

        processed_count += 1

        analysis_repo.update_progress(
            analysis_run.id,
            processed_requirements=processed_count,
        )

        assert (
            analysis_run.processed_requirements
            == processed_count
        )

    # --------------------------------------------------
    # STEP 13: Complete analysis
    # --------------------------------------------------

    analysis_repo.complete_run(
        analysis_run.id
    )

    assert analysis_run.status == "completed"
    assert analysis_run.processed_requirements == 4
    assert analysis_run.completed_at is not None

    # --------------------------------------------------
    # STEP 14: Verify compliance matrix
    # --------------------------------------------------

    results = result_repo.get_by_run(
        analysis_run.id
    )

    assert len(results) == 4

    summary = result_repo.get_compliance_summary(
        analysis_run.id
    )

    assert summary == {
        "compliant": 1,
        "non_compliant": 1,
        "partially_compliant": 1,
        "missing_evidence": 1,
    }

    # --------------------------------------------------
    # STEP 15: Verify technical evidence
    # --------------------------------------------------

    assert evidence_repo.count_by_run(
        analysis_run.id
    ) == 3

    evidence_summary = (
        evidence_repo.get_evidence_summary(
            analysis_run.id
        )
    )

    assert evidence_summary == {
        "supporting": 2,
        "contradicting": 1,
        "contextual": 0,
    }

    missing_evidence = (
        evidence_repo.get_results_without_evidence(
            analysis_run.id
        )
    )

    assert len(missing_evidence) == 1

    assert (
        missing_evidence[0].id
        == saved_results["REQ-004"].id
    )

    # --------------------------------------------------
    # STEP 16: Verify low-confidence review queue
    # --------------------------------------------------

    review_queue = (
        result_repo.get_low_confidence_results(
            analysis_run.id,
            threshold=0.70,
        )
    )

    assert {
        result.id for result in review_queue
    } == {
        saved_results["REQ-003"].id,
        saved_results["REQ-004"].id,
    }

    # --------------------------------------------------
    # STEP 17: Human review
    # --------------------------------------------------

    result_repo.approve_result(
        saved_results["REQ-001"].id,
        review_notes="Capacity specification verified",
    )

    result_repo.approve_result(
        saved_results["REQ-002"].id,
        review_notes="Network deviation verified",
    )

    result_repo.override_result(
        saved_results["REQ-003"].id,
        override_status="missing_evidence",
        review_notes=(
            "Automatic failover is mandatory and "
            "requires explicit OEM confirmation."
        ),
    )

    result_repo.approve_result(
        saved_results["REQ-004"].id,
        review_notes="OEM warranty confirmation required",
    )

    # --------------------------------------------------
    # STEP 18: Verify reviewed compliance matrix
    # --------------------------------------------------

    final_summary = (
        result_repo.get_compliance_summary(
            analysis_run.id,
            use_final_status=True,
        )
    )

    assert final_summary == {
        "compliant": 1,
        "non_compliant": 1,
        "partially_compliant": 0,
        "missing_evidence": 2,
    }

    original_summary = (
        result_repo.get_compliance_summary(
            analysis_run.id,
            use_final_status=False,
        )
    )

    assert original_summary == summary

    assert result_repo.get_review_summary(
        analysis_run.id
    ) == {
        "pending": 0,
        "approved": 3,
        "overridden": 1,
    }

    # --------------------------------------------------
    # STEP 19: Complete project
    # --------------------------------------------------

    project_repo.update_status(
        project.id,
        "completed",
    )

    # Force a fresh read from PostgreSQL.

    db_session.expire_all()

    assert project.status == "completed"
    assert analysis_run.status == "completed"

    assert (
        saved_results["REQ-003"].ai_status
        == "partially_compliant"
    )

    assert (
        saved_results["REQ-003"].final_status
        == "missing_evidence"
    )

    assert result_repo.count_by_run(
        analysis_run.id
    ) == 4

    assert evidence_repo.count_by_run(
        analysis_run.id
    ) == 3
