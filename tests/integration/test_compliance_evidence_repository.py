
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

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

SOURCE_TEXT = (
    "The storage system supports 600 TB usable capacity. "
    "The system supports 25 GbE Ethernet connectivity. "
    "Additional network adapters are optional."
)


# --------------------------------------------------
# Repository fixtures
# --------------------------------------------------


@pytest.fixture
def project_repository(db_session):
    return ProjectRepository(db_session)


@pytest.fixture
def rfp_repository(db_session):
    return RFPDocumentRepository(db_session)


@pytest.fixture
def requirement_repository(db_session):
    return RequirementRepository(db_session)


@pytest.fixture
def product_repository(db_session):
    return OEMProductRepository(db_session)


@pytest.fixture
def document_repository(db_session):
    return OEMDocumentRepository(db_session)


@pytest.fixture
def chunk_repository(db_session):
    return DocumentChunkRepository(db_session)


@pytest.fixture
def analysis_repository(db_session):
    return AnalysisRunRepository(db_session)


@pytest.fixture
def result_repository(db_session):
    return ComplianceResultRepository(db_session)


@pytest.fixture
def evidence_repository(db_session):
    return ComplianceEvidenceRepository(db_session)


# --------------------------------------------------
# Application data fixtures
# --------------------------------------------------


@pytest.fixture
def sample_project(project_repository):

    return project_repository.add(
        Project(
            name="Enterprise Storage Procurement",
            customer_name="Test Enterprise Bank",
            rfp_reference=f"RFP-{uuid4().hex[:12]}",
        )
    )


@pytest.fixture
def sample_rfp(
    rfp_repository,
    sample_project,
):

    document = rfp_repository.add(
        RFPDocument(
            project_id=sample_project.id,
            file_name="customer_rfp.pdf",
            file_path="uploads/rfp/customer_rfp.pdf",
            file_type="pdf",
            file_size=102400,
            file_hash=hashlib.sha256(
                uuid4().bytes
            ).hexdigest(),
        )
    )

    return rfp_repository.update_status(
        document.id,
        "processed",
    )


def create_requirement(document_id):

    return Requirement(
        rfp_document_id=document_id,
        requirement_number=f"REQ-{uuid4().hex[:12]}",
        requirement_text="Minimum 500 TB usable capacity",
        original_text="Minimum 500 TB usable capacity",
        category="Storage",
        priority="mandatory",
        review_status="approved",
        page_number=5,
    )


@pytest.fixture
def sample_requirement(
    requirement_repository,
    sample_rfp,
):

    return requirement_repository.add(
        create_requirement(sample_rfp.id)
    )


@pytest.fixture
def sample_product(product_repository):

    return product_repository.add(
        OEMProduct(
            manufacturer="Test Storage Manufacturer",
            model_name=f"Storage-{uuid4().hex[:12]}",
            category="Enterprise Storage",
        )
    )


def create_oem_document(product_id):

    return OEMDocument(
        product_id=product_id,
        file_name="enterprise_storage_datasheet.pdf",
        file_path=(
            "uploads/oem/enterprise_storage_datasheet.pdf"
        ),
        file_type="pdf",
        file_size=204800,
        file_hash=hashlib.sha256(
            uuid4().bytes
        ).hexdigest(),
        document_type="datasheet",
        document_version="3.0",
    )


@pytest.fixture
def sample_document(
    document_repository,
    sample_product,
):

    document = document_repository.add(
        create_oem_document(sample_product.id)
    )

    return document_repository.update_status(
        document.id,
        "processed",
    )


def create_chunk(
    document_id,
    chunk_index=0,
):

    return DocumentChunk(
        oem_document_id=document_id,
        chunk_index=chunk_index,
        chunk_text=SOURCE_TEXT,
        token_count=len(SOURCE_TEXT.split()),
        page_number=12,
        section_reference="Technical Specifications",
        source_reference={
            "page": 12,
        },
    )


@pytest.fixture
def sample_chunk(
    chunk_repository,
    sample_document,
):

    return chunk_repository.add(
        create_chunk(sample_document.id)
    )


@pytest.fixture
def sample_run(
    analysis_repository,
    sample_project,
    sample_product,
):

    run = analysis_repository.add(
        AnalysisRun(
            project_id=sample_project.id,
            product_id=sample_product.id,
            run_name="Enterprise Storage Analysis",
        )
    )

    return analysis_repository.start_run(
        run.id,
        total_requirements=10,
    )


def create_result(run_id, requirement):

    return ComplianceResult(
        analysis_run_id=run_id,
        requirement_id=requirement.id,
        requirement_snapshot={
            "requirement_number": (
                requirement.requirement_number
            ),
            "requirement_text": (
                requirement.requirement_text
            ),
        },
        ai_status="compliant",
        offered_specification="600 TB usable capacity",
        justification="Offered capacity exceeds requirement",
        confidence_score=0.95,
    )


@pytest.fixture
def sample_result(
    result_repository,
    sample_run,
    sample_requirement,
):

    return result_repository.add(
        create_result(
            sample_run.id,
            sample_requirement,
        )
    )


# --------------------------------------------------
# Evidence helpers
# --------------------------------------------------


def create_evidence(
    result_id,
    chunk_id,
    document,
    evidence_rank=1,
    evidence_type="supporting",
    evidence_text="600 TB usable capacity",
    similarity_score=0.92,
):

    return ComplianceEvidence(
        compliance_result_id=result_id,
        document_chunk_id=chunk_id,
        evidence_text=evidence_text,
        evidence_type=evidence_type,
        evidence_rank=evidence_rank,
        similarity_score=similarity_score,
        page_number=12,
        section_reference="Technical Specifications",
        source_snapshot={
            "file_name": document.file_name,
            "document_version": document.document_version,
            "file_hash": document.file_hash,
            "page_number": 12,
        },
        explanation="Relevant technical specification",
    )


@pytest.fixture
def evidence_factory(
    evidence_repository,
    sample_result,
    sample_chunk,
    sample_document,
):

    def factory(**kwargs):

        return evidence_repository.add(
            create_evidence(
                sample_result.id,
                sample_chunk.id,
                sample_document,
                **kwargs,
            )
        )

    return factory


@pytest.fixture
def sample_evidence(evidence_factory):

    return evidence_factory()


# --------------------------------------------------
# Creation and retrieval
# --------------------------------------------------


def test_create_evidence(
    sample_evidence,
    sample_result,
    sample_chunk,
):

    assert sample_evidence.id is not None

    assert (
        sample_evidence.compliance_result_id
        == sample_result.id
    )

    assert (
        sample_evidence.document_chunk_id
        == sample_chunk.id
    )

    assert sample_evidence.evidence_type == "supporting"
    assert sample_evidence.evidence_rank == 1
    assert sample_evidence.created_at is not None


def test_get_evidence_by_id(
    evidence_repository,
    sample_evidence,
):

    evidence = evidence_repository.get_by_id(
        sample_evidence.id
    )

    assert evidence is not None
    assert evidence.id == sample_evidence.id


def test_get_nonexistent_evidence(
    evidence_repository,
):

    assert evidence_repository.get_by_id(
        uuid4()
    ) is None


def test_store_source_snapshot(
    evidence_repository,
    sample_evidence,
    sample_document,
):

    evidence_repository.refresh(sample_evidence)

    assert sample_evidence.source_snapshot == {
        "file_name": sample_document.file_name,
        "document_version": "3.0",
        "file_hash": sample_document.file_hash,
        "page_number": 12,
    }


def test_source_snapshot_preserved(
    db_session,
    evidence_repository,
    sample_evidence,
    sample_document,
):

    sample_document.document_version = "4.0"

    db_session.flush()

    evidence_repository.refresh(sample_evidence)

    assert (
        sample_evidence.source_snapshot[
            "document_version"
        ]
        == "3.0"
    )


def test_add_multiple_evidence(
    evidence_repository,
    sample_result,
    sample_chunk,
    sample_document,
):

    evidence_records = [
        create_evidence(
            sample_result.id,
            sample_chunk.id,
            sample_document,
            evidence_rank=index,
        )
        for index in range(1, 4)
    ]

    saved = evidence_repository.add_many(
        evidence_records
    )

    assert len(saved) == 3

    assert all(
        evidence.id is not None
        for evidence in saved
    )


def test_add_empty_evidence_list(
    evidence_repository,
):

    assert evidence_repository.add_many([]) == []


# --------------------------------------------------
# Evidence validation
# --------------------------------------------------


def test_reject_fabricated_evidence(
    evidence_factory,
):

    with pytest.raises(ValueError):

        evidence_factory(
            evidence_text="900 TB usable capacity",
        )


@pytest.mark.parametrize(
    "evidence_text",
    ["", "   "],
)
def test_reject_empty_evidence(
    evidence_factory,
    evidence_text,
):

    with pytest.raises(ValueError):

        evidence_factory(
            evidence_text=evidence_text,
        )


def test_reject_invalid_evidence_type(
    evidence_factory,
):

    with pytest.raises(ValueError):

        evidence_factory(
            evidence_type="invalid_type",
        )


@pytest.mark.parametrize(
    "evidence_rank",
    [0, -1],
)
def test_reject_invalid_evidence_rank(
    evidence_factory,
    evidence_rank,
):

    with pytest.raises(ValueError):

        evidence_factory(
            evidence_rank=evidence_rank,
        )


@pytest.mark.parametrize(
    "similarity_score",
    [-1.1, 1.1],
)
def test_reject_invalid_similarity_score(
    evidence_factory,
    similarity_score,
):

    with pytest.raises(ValueError):

        evidence_factory(
            similarity_score=similarity_score,
        )


def test_allow_null_similarity_score(
    evidence_factory,
):

    evidence = evidence_factory(
        similarity_score=None,
    )

    assert evidence.similarity_score is None


def test_reject_invalid_page_number(
    evidence_repository,
    sample_result,
    sample_chunk,
    sample_document,
):

    evidence = create_evidence(
        sample_result.id,
        sample_chunk.id,
        sample_document,
    )

    evidence.page_number = 0

    with pytest.raises(ValueError):

        evidence_repository.add(evidence)


def test_reject_empty_source_snapshot(
    evidence_repository,
    sample_result,
    sample_chunk,
    sample_document,
):

    evidence = create_evidence(
        sample_result.id,
        sample_chunk.id,
        sample_document,
    )

    evidence.source_snapshot = {}

    with pytest.raises(ValueError):

        evidence_repository.add(evidence)


def test_reject_nonexistent_result(
    evidence_repository,
    sample_chunk,
    sample_document,
):

    evidence = create_evidence(
        uuid4(),
        sample_chunk.id,
        sample_document,
    )

    with pytest.raises(ValueError):

        evidence_repository.add(evidence)


def test_reject_nonexistent_chunk(
    evidence_repository,
    sample_result,
    sample_document,
):

    evidence = create_evidence(
        sample_result.id,
        uuid4(),
        sample_document,
    )

    with pytest.raises(ValueError):

        evidence_repository.add(evidence)


def test_duplicate_evidence_rank_rejected(
    db_session,
    evidence_factory,
    sample_evidence,
):

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():

            evidence_factory(
                evidence_rank=1,
            )


# --------------------------------------------------
# OEM product isolation
# --------------------------------------------------


def test_reject_evidence_from_different_product(
    product_repository,
    document_repository,
    chunk_repository,
    evidence_repository,
    sample_result,
):

    second_product = product_repository.add(
        OEMProduct(
            manufacturer="Independent Manufacturer",
            model_name=f"Model-{uuid4().hex[:12]}",
            category="Enterprise Storage",
        )
    )

    second_document = document_repository.add(
        create_oem_document(second_product.id)
    )

    document_repository.update_status(
        second_document.id,
        "processed",
    )

    second_chunk = chunk_repository.add(
        create_chunk(second_document.id)
    )

    evidence = create_evidence(
        sample_result.id,
        second_chunk.id,
        second_document,
    )

    with pytest.raises(
        ValueError,
        match="different OEM product",
    ):

        evidence_repository.add(evidence)


def test_accept_evidence_from_another_document_same_product(
    document_repository,
    chunk_repository,
    evidence_repository,
    sample_product,
    sample_result,
):

    second_document = document_repository.add(
        create_oem_document(sample_product.id)
    )

    document_repository.update_status(
        second_document.id,
        "processed",
    )

    second_chunk = chunk_repository.add(
        create_chunk(second_document.id)
    )

    evidence = evidence_repository.add(
        create_evidence(
            sample_result.id,
            second_chunk.id,
            second_document,
        )
    )

    assert evidence.id is not None

    assert (
        evidence.document_chunk_id
        == second_chunk.id
    )


# --------------------------------------------------
# Retrieval and filtering
# --------------------------------------------------


def test_get_evidence_by_result(
    evidence_repository,
    sample_result,
    sample_evidence,
):

    records = evidence_repository.get_by_result(
        sample_result.id
    )

    assert sample_evidence.id in {
        evidence.id for evidence in records
    }


def test_get_evidence_by_chunk(
    evidence_repository,
    sample_chunk,
    sample_evidence,
):

    records = evidence_repository.get_by_chunk(
        sample_chunk.id
    )

    assert sample_evidence.id in {
        evidence.id for evidence in records
    }


def test_get_evidence_by_run(
    evidence_repository,
    sample_run,
    sample_evidence,
):

    records = evidence_repository.get_by_run(
        sample_run.id
    )

    assert sample_evidence.id in {
        evidence.id for evidence in records
    }


def test_get_evidence_by_document(
    evidence_repository,
    sample_document,
    sample_evidence,
):

    records = evidence_repository.get_by_document(
        sample_document.id
    )

    assert sample_evidence.id in {
        evidence.id for evidence in records
    }


def test_filter_evidence_by_type(
    evidence_repository,
    sample_result,
    evidence_factory,
):

    supporting = evidence_factory(
        evidence_rank=1,
        evidence_type="supporting",
    )

    contextual = evidence_factory(
        evidence_rank=2,
        evidence_type="contextual",
        evidence_text="Additional network adapters are optional.",
    )

    records = evidence_repository.get_by_type(
        sample_result.id,
        "supporting",
    )

    evidence_ids = {
        evidence.id for evidence in records
    }

    assert supporting.id in evidence_ids
    assert contextual.id not in evidence_ids


def test_get_evidence_by_rank(
    evidence_repository,
    sample_result,
    evidence_factory,
):

    second = evidence_factory(
        evidence_rank=2,
    )

    evidence = evidence_repository.get_by_rank(
        sample_result.id,
        2,
    )

    assert evidence is not None
    assert evidence.id == second.id


def test_evidence_rank_ordering(
    evidence_repository,
    sample_result,
    evidence_factory,
):

    for rank in [3, 1, 2]:

        evidence_factory(
            evidence_rank=rank,
        )

    records = evidence_repository.get_by_result(
        sample_result.id
    )

    assert [
        evidence.evidence_rank
        for evidence in records
    ] == [1, 2, 3]


def test_get_top_evidence(
    evidence_repository,
    sample_result,
    evidence_factory,
):

    for rank in [3, 1, 2]:

        evidence_factory(
            evidence_rank=rank,
        )

    records = evidence_repository.get_top_evidence(
        sample_result.id,
        limit=2,
    )

    assert len(records) == 2

    assert [
        evidence.evidence_rank
        for evidence in records
    ] == [1, 2]


# --------------------------------------------------
# Evidence statistics
# --------------------------------------------------


def test_count_evidence_by_result(
    evidence_repository,
    sample_result,
    evidence_factory,
):

    for rank in range(1, 4):

        evidence_factory(
            evidence_rank=rank,
        )

    assert evidence_repository.count_by_result(
        sample_result.id
    ) == 3


def test_count_evidence_by_run(
    evidence_repository,
    sample_run,
    evidence_factory,
):

    evidence_factory(evidence_rank=1)
    evidence_factory(evidence_rank=2)

    assert evidence_repository.count_by_run(
        sample_run.id
    ) == 2


def test_evidence_summary(
    evidence_repository,
    sample_run,
    evidence_factory,
):

    evidence_factory(
        evidence_rank=1,
        evidence_type="supporting",
    )

    evidence_factory(
        evidence_rank=2,
        evidence_type="supporting",
    )

    evidence_factory(
        evidence_rank=3,
        evidence_type="contextual",
    )

    summary = evidence_repository.get_evidence_summary(
        sample_run.id
    )

    assert summary == {
        "supporting": 2,
        "contradicting": 0,
        "contextual": 1,
    }


# --------------------------------------------------
# Missing evidence detection
# --------------------------------------------------


def test_get_results_without_evidence(
    evidence_repository,
    sample_run,
    sample_result,
):

    results = (
        evidence_repository.get_results_without_evidence(
            sample_run.id
        )
    )

    assert sample_result.id in {
        result.id for result in results
    }


def test_exclude_results_with_evidence(
    evidence_repository,
    sample_run,
    sample_result,
    sample_evidence,
):

    results = (
        evidence_repository.get_results_without_evidence(
            sample_run.id
        )
    )

    assert sample_result.id not in {
        result.id for result in results
    }


def test_missing_evidence_result_isolation(
    requirement_repository,
    result_repository,
    evidence_repository,
    sample_rfp,
    sample_run,
    sample_result,
    sample_evidence,
):

    second_requirement = requirement_repository.add(
        create_requirement(sample_rfp.id)
    )

    second_result = result_repository.add(
        create_result(
            sample_run.id,
            second_requirement,
        )
    )

    results = (
        evidence_repository.get_results_without_evidence(
            sample_run.id
        )
    )

    result_ids = {
        result.id for result in results
    }

    assert second_result.id in result_ids
    assert sample_result.id not in result_ids


# --------------------------------------------------
# Pagination
# --------------------------------------------------


def test_evidence_pagination(
    evidence_repository,
    sample_result,
    evidence_factory,
):

    for rank in range(1, 4):

        evidence_factory(
            evidence_rank=rank,
        )

    first_page = evidence_repository.get_by_result(
        sample_result.id,
        offset=0,
        limit=2,
    )

    second_page = evidence_repository.get_by_result(
        sample_result.id,
        offset=2,
        limit=2,
    )

    assert len(first_page) == 2
    assert len(second_page) == 1

    assert {
        evidence.id for evidence in first_page
    }.isdisjoint({
        evidence.id for evidence in second_page
    })


def test_invalid_pagination(
    evidence_repository,
    sample_result,
):

    with pytest.raises(ValueError):

        evidence_repository.get_by_result(
            sample_result.id,
            offset=-1,
            limit=10,
        )
