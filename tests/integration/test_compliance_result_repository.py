
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from backend.models import (
    Project,
    RFPDocument,
    Requirement,
    OEMProduct,
    AnalysisRun,
    ComplianceResult,
)

from backend.repositories import (
    ProjectRepository,
    RFPDocumentRepository,
    RequirementRepository,
    OEMProductRepository,
    AnalysisRunRepository,
    ComplianceResultRepository,
)


pytestmark = pytest.mark.integration


# --------------------------------------------------
# Fixtures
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
def analysis_repository(db_session):
    return AnalysisRunRepository(db_session)


@pytest.fixture
def result_repository(db_session):
    return ComplianceResultRepository(db_session)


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
def sample_document(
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


def create_requirement(
    document_id,
    requirement_text="Minimum 500 TB usable capacity",
):

    return Requirement(
        rfp_document_id=document_id,
        requirement_number=f"REQ-{uuid4().hex[:12]}",
        requirement_text=requirement_text,
        original_text=requirement_text,
        category="Storage",
        priority="mandatory",
        review_status="approved",
        page_number=12,
    )


@pytest.fixture
def sample_requirement(
    requirement_repository,
    sample_document,
):

    return requirement_repository.add(
        create_requirement(sample_document.id)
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


def create_result(
    run_id,
    requirement,
    ai_status="compliant",
    confidence_score=0.95,
):

    return ComplianceResult(
        analysis_run_id=run_id,
        requirement_id=requirement.id,
        requirement_snapshot={
            "requirement_id": str(requirement.id),
            "requirement_number": (
                requirement.requirement_number
            ),
            "requirement_text": (
                requirement.requirement_text
            ),
            "priority": requirement.priority,
        },
        ai_status=ai_status,
        offered_specification="600 TB usable capacity",
        justification="Synthetic compliance decision",
        confidence_score=confidence_score,
        comparison_details={
            "required_value": 500,
            "offered_value": 600,
            "unit": "TB",
        },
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


@pytest.fixture
def result_factory(
    result_repository,
    requirement_repository,
    sample_document,
    sample_run,
):

    def factory(
        ai_status="compliant",
        confidence_score=0.95,
    ):

        requirement = requirement_repository.add(
            create_requirement(sample_document.id)
        )

        return result_repository.add(
            create_result(
                sample_run.id,
                requirement,
                ai_status=ai_status,
                confidence_score=confidence_score,
            )
        )

    return factory


# --------------------------------------------------
# Creation and retrieval
# --------------------------------------------------


def test_create_compliance_result(
    sample_result,
    sample_run,
    sample_requirement,
):

    assert sample_result.id is not None

    assert (
        sample_result.analysis_run_id
        == sample_run.id
    )

    assert (
        sample_result.requirement_id
        == sample_requirement.id
    )

    assert sample_result.ai_status == "compliant"
    assert sample_result.created_at is not None


def test_default_review_values(sample_result):

    assert sample_result.review_status == "pending"
    assert sample_result.override_status is None
    assert sample_result.review_notes is None
    assert sample_result.reviewed_at is None
    assert sample_result.final_status == "compliant"


def test_get_result_by_id(
    result_repository,
    sample_result,
):

    result = result_repository.get_by_id(
        sample_result.id
    )

    assert result is not None
    assert result.id == sample_result.id


def test_get_nonexistent_result(result_repository):

    assert result_repository.get_by_id(
        uuid4()
    ) is None


def test_requirement_snapshot(
    result_repository,
    sample_result,
    sample_requirement,
):

    result_repository.refresh(sample_result)

    assert (
        sample_result.requirement_snapshot[
            "requirement_text"
        ]
        == sample_requirement.requirement_text
    )


def test_snapshot_preserves_original_requirement(
    db_session,
    result_repository,
    sample_result,
    sample_requirement,
):

    original_text = sample_requirement.requirement_text

    sample_requirement.requirement_text = (
        "Minimum 800 TB usable capacity"
    )

    db_session.flush()

    result_repository.refresh(sample_result)

    assert (
        sample_result.requirement_snapshot[
            "requirement_text"
        ]
        == original_text
    )


def test_add_multiple_results(
    result_repository,
    requirement_repository,
    sample_document,
    sample_run,
):

    requirements = requirement_repository.add_many([
        create_requirement(sample_document.id)
        for _ in range(3)
    ])

    results = [
        create_result(
            sample_run.id,
            requirement,
        )
        for requirement in requirements
    ]

    saved = result_repository.add_many(results)

    assert len(saved) == 3

    assert all(
        result.id is not None
        for result in saved
    )

    assert result_repository.count_by_run(
        sample_run.id
    ) == 3


def test_add_empty_result_list(result_repository):

    assert result_repository.add_many([]) == []


# --------------------------------------------------
# Database constraints
# --------------------------------------------------


def test_duplicate_result_rejected(
    db_session,
    result_repository,
    sample_run,
    sample_requirement,
    sample_result,
):

    duplicate = create_result(
        sample_run.id,
        sample_requirement,
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            result_repository.add(duplicate)


def test_same_requirement_allowed_in_different_runs(
    analysis_repository,
    result_repository,
    sample_run,
    sample_requirement,
    sample_result,
):

    second_run = analysis_repository.add(
        AnalysisRun(
            project_id=sample_run.project_id,
            product_id=sample_run.product_id,
            run_name="Second Analysis",
        )
    )

    analysis_repository.start_run(
        second_run.id,
        total_requirements=10,
    )

    second_result = result_repository.add(
        create_result(
            second_run.id,
            sample_requirement,
        )
    )

    assert second_result.id != sample_result.id

    assert (
        second_result.requirement_id
        == sample_result.requirement_id
    )


@pytest.mark.parametrize(
    "confidence_score",
    [-0.1, 1.1],
)
def test_invalid_confidence_score_rejected(
    db_session,
    result_repository,
    sample_run,
    sample_requirement,
    confidence_score,
):

    result = create_result(
        sample_run.id,
        sample_requirement,
        confidence_score=confidence_score,
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            result_repository.add(result)


def test_invalid_ai_status_rejected(
    db_session,
    result_repository,
    sample_run,
    sample_requirement,
):

    result = create_result(
        sample_run.id,
        sample_requirement,
        ai_status="invalid_status",
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            result_repository.add(result)


# --------------------------------------------------
# Filtering and retrieval
# --------------------------------------------------


def test_get_results_by_run(
    result_repository,
    sample_run,
    sample_result,
):

    results = result_repository.get_by_run(
        sample_run.id
    )

    assert sample_result.id in {
        result.id for result in results
    }


def test_get_result_by_run_and_requirement(
    result_repository,
    sample_result,
):

    result = (
        result_repository.get_by_run_and_requirement(
            sample_result.analysis_run_id,
            sample_result.requirement_id,
        )
    )

    assert result is not None
    assert result.id == sample_result.id


def test_filter_by_ai_status(
    result_repository,
    sample_run,
    result_factory,
):

    compliant = result_factory("compliant")
    non_compliant = result_factory("non_compliant")

    results = result_repository.get_by_ai_status(
        sample_run.id,
        "compliant",
    )

    result_ids = {
        result.id for result in results
    }

    assert compliant.id in result_ids
    assert non_compliant.id not in result_ids


def test_filter_by_final_status(
    result_repository,
    sample_run,
    sample_result,
):

    result_repository.override_result(
        sample_result.id,
        override_status="non_compliant",
        review_notes="Specification verification failed",
    )

    results = result_repository.get_by_final_status(
        sample_run.id,
        "non_compliant",
    )

    assert sample_result.id in {
        result.id for result in results
    }


def test_invalid_ai_status_filter(
    result_repository,
    sample_run,
):

    with pytest.raises(ValueError):

        result_repository.get_by_ai_status(
            sample_run.id,
            "invalid_status",
        )


def test_filter_by_review_status(
    result_repository,
    sample_run,
    result_factory,
):

    pending = result_factory()
    approved = result_factory()

    result_repository.approve_result(
        approved.id
    )

    results = result_repository.get_by_review_status(
        sample_run.id,
        "pending",
    )

    result_ids = {
        result.id for result in results
    }

    assert pending.id in result_ids
    assert approved.id not in result_ids


# --------------------------------------------------
# Confidence-based review
# --------------------------------------------------


def test_get_low_confidence_results(
    result_repository,
    sample_run,
    result_factory,
):

    low = result_factory(
        confidence_score=0.40
    )

    high = result_factory(
        confidence_score=0.95
    )

    results = (
        result_repository.get_low_confidence_results(
            sample_run.id,
            threshold=0.70,
        )
    )

    result_ids = {
        result.id for result in results
    }

    assert low.id in result_ids
    assert high.id not in result_ids


def test_low_confidence_excludes_reviewed_results(
    result_repository,
    sample_run,
    result_factory,
):

    result = result_factory(
        confidence_score=0.40
    )

    result_repository.approve_result(result.id)

    results = (
        result_repository.get_low_confidence_results(
            sample_run.id,
            threshold=0.70,
        )
    )

    assert result.id not in {
        item.id for item in results
    }


def test_low_confidence_excludes_null_scores(
    result_repository,
    sample_run,
    result_factory,
):

    result = result_factory(
        confidence_score=None
    )

    results = (
        result_repository.get_low_confidence_results(
            sample_run.id,
            threshold=0.70,
        )
    )

    assert result.id not in {
        item.id for item in results
    }


# --------------------------------------------------
# Human approval
# --------------------------------------------------


def test_approve_compliance_result(
    result_repository,
    sample_result,
):

    result = result_repository.approve_result(
        sample_result.id,
        review_notes="Verified against OEM datasheet",
    )

    assert result.review_status == "approved"
    assert result.override_status is None
    assert result.ai_status == "compliant"
    assert result.final_status == "compliant"
    assert result.reviewed_at is not None

    assert result.review_notes == (
        "Verified against OEM datasheet"
    )


def test_cannot_approve_already_reviewed_result(
    result_repository,
    sample_result,
):

    result_repository.approve_result(
        sample_result.id
    )

    with pytest.raises(ValueError):

        result_repository.approve_result(
            sample_result.id
        )


def test_approve_nonexistent_result(
    result_repository,
):

    assert result_repository.approve_result(
        uuid4()
    ) is None


# --------------------------------------------------
# Manual override
# --------------------------------------------------


def test_override_compliance_result(
    result_repository,
    sample_result,
):

    result = result_repository.override_result(
        sample_result.id,
        override_status="non_compliant",
        review_notes="Capacity specification is incorrect",
    )

    assert result.review_status == "overridden"
    assert result.override_status == "non_compliant"
    assert result.final_status == "non_compliant"
    assert result.reviewed_at is not None

    # Preserve the original AI decision.
    assert result.ai_status == "compliant"


@pytest.mark.parametrize(
    "review_notes",
    ["", "   "],
)
def test_override_requires_review_notes(
    result_repository,
    sample_result,
    review_notes,
):

    with pytest.raises(ValueError):

        result_repository.override_result(
            sample_result.id,
            override_status="non_compliant",
            review_notes=review_notes,
        )


def test_override_requires_different_status(
    result_repository,
    sample_result,
):

    with pytest.raises(ValueError):

        result_repository.override_result(
            sample_result.id,
            override_status="compliant",
            review_notes="Same status",
        )


def test_invalid_override_status(
    result_repository,
    sample_result,
):

    with pytest.raises(ValueError):

        result_repository.override_result(
            sample_result.id,
            override_status="invalid_status",
            review_notes="Invalid decision",
        )


def test_cannot_override_approved_result(
    result_repository,
    sample_result,
):

    result_repository.approve_result(
        sample_result.id
    )

    with pytest.raises(ValueError):

        result_repository.override_result(
            sample_result.id,
            override_status="non_compliant",
            review_notes="Requires another review",
        )


def test_override_nonexistent_result(
    result_repository,
):

    assert result_repository.override_result(
        uuid4(),
        override_status="non_compliant",
        review_notes="Test review",
    ) is None


# --------------------------------------------------
# Reset review
# --------------------------------------------------


def test_reset_compliance_review(
    result_repository,
    sample_result,
):

    result_repository.override_result(
        sample_result.id,
        override_status="non_compliant",
        review_notes="Manual correction",
    )

    result = result_repository.reset_review(
        sample_result.id
    )

    assert result.review_status == "pending"
    assert result.override_status is None
    assert result.review_notes is None
    assert result.reviewed_at is None
    assert result.ai_status == "compliant"
    assert result.final_status == "compliant"


def test_reset_nonexistent_result(
    result_repository,
):

    assert result_repository.reset_review(
        uuid4()
    ) is None


# --------------------------------------------------
# Dashboard statistics
# --------------------------------------------------


def test_count_results_by_run(
    result_repository,
    sample_run,
    result_factory,
):

    for _ in range(3):
        result_factory()

    assert result_repository.count_by_run(
        sample_run.id
    ) == 3


def test_ai_compliance_summary(
    result_repository,
    sample_run,
    result_factory,
):

    result_factory("compliant")
    result_factory("compliant")
    result_factory("non_compliant")
    result_factory("partially_compliant")
    result_factory("missing_evidence")

    summary = result_repository.get_compliance_summary(
        sample_run.id,
        use_final_status=False,
    )

    assert summary == {
        "compliant": 2,
        "non_compliant": 1,
        "partially_compliant": 1,
        "missing_evidence": 1,
    }


def test_final_compliance_summary(
    result_repository,
    sample_run,
    result_factory,
):

    first = result_factory("compliant")
    result_factory("compliant")
    result_factory("non_compliant")

    result_repository.override_result(
        first.id,
        override_status="non_compliant",
        review_notes="Manual verification",
    )

    ai_summary = (
        result_repository.get_compliance_summary(
            sample_run.id,
            use_final_status=False,
        )
    )

    final_summary = (
        result_repository.get_compliance_summary(
            sample_run.id,
            use_final_status=True,
        )
    )

    assert ai_summary["compliant"] == 2
    assert ai_summary["non_compliant"] == 1

    assert final_summary["compliant"] == 1
    assert final_summary["non_compliant"] == 2


def test_review_summary(
    result_repository,
    sample_run,
    result_factory,
):

    result_factory()

    approved = result_factory()
    overridden = result_factory()

    result_repository.approve_result(
        approved.id
    )

    result_repository.override_result(
        overridden.id,
        override_status="non_compliant",
        review_notes="Manual correction",
    )

    summary = result_repository.get_review_summary(
        sample_run.id
    )

    assert summary == {
        "pending": 1,
        "approved": 1,
        "overridden": 1,
    }


# --------------------------------------------------
# Analysis run isolation
# --------------------------------------------------


def test_compliance_result_run_isolation(
    analysis_repository,
    result_repository,
    sample_run,
    sample_requirement,
    sample_result,
):

    second_run = analysis_repository.add(
        AnalysisRun(
            project_id=sample_run.project_id,
            product_id=sample_run.product_id,
            run_name="Independent Analysis Run",
        )
    )

    analysis_repository.start_run(
        second_run.id,
        total_requirements=10,
    )

    second_result = result_repository.add(
        create_result(
            second_run.id,
            sample_requirement,
        )
    )

    results = result_repository.get_by_run(
        sample_run.id
    )

    result_ids = {
        result.id for result in results
    }

    assert sample_result.id in result_ids
    assert second_result.id not in result_ids


# --------------------------------------------------
# Pagination
# --------------------------------------------------


def test_compliance_result_pagination(
    result_repository,
    sample_run,
    result_factory,
):

    for _ in range(3):
        result_factory()

    first_page = result_repository.get_by_run(
        sample_run.id,
        offset=0,
        limit=2,
    )

    second_page = result_repository.get_by_run(
        sample_run.id,
        offset=2,
        limit=2,
    )

    assert len(first_page) == 2
    assert len(second_page) == 1

    assert {
        result.id for result in first_page
    }.isdisjoint({
        result.id for result in second_page
    })


def test_invalid_pagination(
    result_repository,
    sample_run,
):

    with pytest.raises(ValueError):

        result_repository.get_by_run(
            sample_run.id,
            offset=-1,
            limit=10,
        )
