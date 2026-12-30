
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import (
    Project,
    RFPDocument,
    Requirement,
)
from backend.repositories import (
    ProjectRepository,
    RFPDocumentRepository,
    RequirementRepository,
)


pytestmark = pytest.mark.integration


@pytest.fixture
def project_repository(db_session: Session):

    return ProjectRepository(db_session)


@pytest.fixture
def rfp_repository(db_session: Session):

    return RFPDocumentRepository(db_session)


@pytest.fixture
def requirement_repository(db_session: Session):

    return RequirementRepository(db_session)


@pytest.fixture
def sample_project(project_repository):

    return project_repository.add(
        Project(
            name="Enterprise Storage Procurement",
            customer_name="Test Enterprise Bank",
            rfp_reference=f"RFP-{uuid4().hex[:12]}",
        )
    )


def create_rfp_document(
    project_id,
    file_name="customer_rfp.pdf",
):

    return RFPDocument(
        project_id=project_id,
        file_name=file_name,
        file_path=f"uploads/rfp/{file_name}",
        file_type="pdf",
        file_size=102400,
        file_hash=hashlib.sha256(
            uuid4().bytes
        ).hexdigest(),
    )


@pytest.fixture
def sample_document(
    rfp_repository,
    sample_project,
):

    document = rfp_repository.add(
        create_rfp_document(sample_project.id)
    )

    return rfp_repository.update_status(
        document.id,
        "processed",
    )


def create_requirement(
    document_id,
    requirement_number=None,
    requirement_text="Minimum 500 TB usable capacity",
    category="Storage",
    priority="mandatory",
    review_status="pending",
    page_number=12,
):

    if requirement_number is None:
        requirement_number = (
            f"REQ-{uuid4().hex[:12]}"
        )

    return Requirement(
        rfp_document_id=document_id,
        requirement_number=requirement_number,
        requirement_text=requirement_text,
        original_text=requirement_text,
        category=category,
        priority=priority,
        review_status=review_status,
        page_number=page_number,
        section_reference="Technical Specifications",
        source_reference={
            "page": page_number,
        },
    )


@pytest.fixture
def sample_requirement(
    requirement_repository,
    sample_document,
):

    requirement = create_requirement(
        sample_document.id,
        requirement_number="REQ-001",
    )

    requirement.subcategory = "Capacity"

    requirement.extracted_specifications = {
        "parameter": "usable_capacity",
        "operator": ">=",
        "value": 500,
        "unit": "TB",
    }

    return requirement_repository.add(requirement)


# --------------------------------------------------
# Requirement creation and retrieval
# --------------------------------------------------


def test_create_requirement(
    sample_requirement,
    sample_document,
):

    assert sample_requirement.id is not None

    assert (
        sample_requirement.rfp_document_id
        == sample_document.id
    )

    assert sample_requirement.requirement_number == "REQ-001"
    assert sample_requirement.category == "Storage"
    assert sample_requirement.created_at is not None


def test_default_requirement_values(
    requirement_repository,
    sample_document,
):

    requirement = requirement_repository.add(
        Requirement(
            rfp_document_id=sample_document.id,
            requirement_number="REQ-DEFAULT",
            requirement_text="Support encryption",
            original_text="Support encryption",
        )
    )

    assert requirement.priority == "unspecified"
    assert requirement.review_status == "pending"


def test_store_structured_specifications(
    requirement_repository,
    sample_requirement,
):

    requirement = requirement_repository.refresh(
        sample_requirement
    )

    # Read from the refreshed ORM instance.
    assert sample_requirement.extracted_specifications == {
        "parameter": "usable_capacity",
        "operator": ">=",
        "value": 500,
        "unit": "TB",
    }


def test_get_requirement_by_id(
    requirement_repository,
    sample_requirement,
):

    requirement = requirement_repository.get_by_id(
        sample_requirement.id
    )

    assert requirement is not None
    assert requirement.id == sample_requirement.id


def test_get_nonexistent_requirement(
    requirement_repository,
):

    assert requirement_repository.get_by_id(
        uuid4()
    ) is None


def test_add_multiple_requirements(
    requirement_repository,
    sample_document,
):

    requirements = [
        create_requirement(
            sample_document.id,
            requirement_number="REQ-001",
        ),
        create_requirement(
            sample_document.id,
            requirement_number="REQ-002",
            requirement_text="Dual controllers",
            category="Hardware",
        ),
        create_requirement(
            sample_document.id,
            requirement_number="REQ-003",
            requirement_text="25 GbE connectivity",
            category="Networking",
        ),
    ]

    saved = requirement_repository.add_many(
        requirements
    )

    assert len(saved) == 3

    assert all(
        requirement.id is not None
        for requirement in saved
    )

    assert requirement_repository.count_by_document(
        sample_document.id
    ) == 3


def test_add_empty_requirement_list(
    requirement_repository,
):

    assert requirement_repository.add_many([]) == []


# --------------------------------------------------
# Duplicate prevention
# --------------------------------------------------


def test_duplicate_requirement_number_rejected(
    db_session,
    requirement_repository,
    sample_requirement,
):

    duplicate = create_requirement(
        sample_requirement.rfp_document_id,
        requirement_number=(
            sample_requirement.requirement_number
        ),
    )

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            requirement_repository.add(duplicate)

    assert requirement_repository.get_by_id(
        sample_requirement.id
    ) is not None


def test_same_number_allowed_in_different_documents(
    rfp_repository,
    requirement_repository,
    sample_project,
    sample_requirement,
):

    second_document = rfp_repository.add(
        create_rfp_document(
            sample_project.id,
            "additional_rfp.pdf",
        )
    )

    second_requirement = requirement_repository.add(
        create_requirement(
            second_document.id,
            requirement_number="REQ-001",
        )
    )

    assert second_requirement.id != sample_requirement.id

    assert (
        second_requirement.requirement_number
        == sample_requirement.requirement_number
    )


# --------------------------------------------------
# Requirement filtering
# --------------------------------------------------


def test_get_requirements_by_document(
    requirement_repository,
    sample_document,
    sample_requirement,
):

    requirements = (
        requirement_repository.get_by_document(
            sample_document.id
        )
    )

    assert sample_requirement.id in {
        requirement.id for requirement in requirements
    }


def test_get_requirements_by_project(
    rfp_repository,
    requirement_repository,
    sample_project,
    sample_requirement,
):

    second_document = rfp_repository.add(
        create_rfp_document(
            sample_project.id,
            "additional_requirements.pdf",
        )
    )

    second_requirement = requirement_repository.add(
        create_requirement(second_document.id)
    )

    requirements = requirement_repository.get_by_project(
        sample_project.id
    )

    requirement_ids = {
        requirement.id for requirement in requirements
    }

    assert sample_requirement.id in requirement_ids
    assert second_requirement.id in requirement_ids


def test_get_by_requirement_number(
    requirement_repository,
    sample_document,
    sample_requirement,
):

    requirement = (
        requirement_repository.get_by_requirement_number(
            sample_document.id,
            "REQ-001",
        )
    )

    assert requirement is not None
    assert requirement.id == sample_requirement.id


def test_filter_by_category(
    requirement_repository,
    sample_document,
    sample_requirement,
):

    networking_requirement = requirement_repository.add(
        create_requirement(
            sample_document.id,
            category="Networking",
            requirement_text="25 GbE connectivity",
        )
    )

    requirements = requirement_repository.get_by_category(
        sample_document.id,
        "storage",
    )

    requirement_ids = {
        requirement.id for requirement in requirements
    }

    assert sample_requirement.id in requirement_ids
    assert networking_requirement.id not in requirement_ids


def test_filter_by_priority(
    requirement_repository,
    sample_document,
    sample_requirement,
):

    optional_requirement = requirement_repository.add(
        create_requirement(
            sample_document.id,
            priority="optional",
        )
    )

    requirements = requirement_repository.get_by_priority(
        sample_document.id,
        "mandatory",
    )

    requirement_ids = {
        requirement.id for requirement in requirements
    }

    assert sample_requirement.id in requirement_ids
    assert optional_requirement.id not in requirement_ids


def test_invalid_priority_rejected(
    requirement_repository,
    sample_document,
):

    with pytest.raises(ValueError):

        requirement_repository.get_by_priority(
            sample_document.id,
            "invalid_priority",
        )


def test_filter_by_review_status(
    requirement_repository,
    sample_document,
    sample_requirement,
):

    approved = requirement_repository.add(
        create_requirement(
            sample_document.id,
            review_status="approved",
        )
    )

    requirements = (
        requirement_repository.get_by_review_status(
            sample_document.id,
            "pending",
        )
    )

    requirement_ids = {
        requirement.id for requirement in requirements
    }

    assert sample_requirement.id in requirement_ids
    assert approved.id not in requirement_ids


# --------------------------------------------------
# Human review and approval
# --------------------------------------------------


def test_approve_requirement(
    requirement_repository,
    sample_requirement,
):

    requirement = (
        requirement_repository.update_review_status(
            sample_requirement.id,
            "approved",
            review_notes="Verified against original RFP",
        )
    )

    assert requirement is not None
    assert requirement.review_status == "approved"

    assert requirement.review_notes == (
        "Verified against original RFP"
    )


def test_reject_requirement(
    requirement_repository,
    sample_requirement,
):

    requirement = (
        requirement_repository.update_review_status(
            sample_requirement.id,
            "rejected",
            review_notes="Incorrect AI extraction",
        )
    )

    assert requirement.review_status == "rejected"

    assert requirement.review_notes == (
        "Incorrect AI extraction"
    )


def test_rejection_requires_review_notes(
    requirement_repository,
    sample_requirement,
):

    with pytest.raises(ValueError):

        requirement_repository.update_review_status(
            sample_requirement.id,
            "rejected",
        )


def test_invalid_review_status(
    requirement_repository,
    sample_requirement,
):

    with pytest.raises(ValueError):

        requirement_repository.update_review_status(
            sample_requirement.id,
            "invalid_status",
        )


def test_review_nonexistent_requirement(
    requirement_repository,
):

    result = requirement_repository.update_review_status(
        uuid4(),
        "approved",
    )

    assert result is None


def test_get_approved_requirements(
    requirement_repository,
    sample_project,
    sample_document,
    sample_requirement,
):

    approved = requirement_repository.add(
        create_requirement(
            sample_document.id,
            review_status="approved",
        )
    )

    rejected = requirement_repository.add(
        create_requirement(sample_document.id)
    )

    requirement_repository.update_review_status(
        rejected.id,
        "rejected",
        review_notes="Not a technical requirement",
    )

    requirements = (
        requirement_repository.get_approved_requirements(
            sample_project.id
        )
    )

    requirement_ids = {
        requirement.id for requirement in requirements
    }

    assert approved.id in requirement_ids
    assert rejected.id not in requirement_ids
    assert sample_requirement.id not in requirement_ids


def test_approved_requirements_exclude_unprocessed_documents(
    rfp_repository,
    requirement_repository,
    sample_project,
):

    unprocessed_document = rfp_repository.add(
        create_rfp_document(sample_project.id)
    )

    approved = requirement_repository.add(
        create_requirement(
            unprocessed_document.id,
            review_status="approved",
        )
    )

    requirements = (
        requirement_repository.get_approved_requirements(
            sample_project.id
        )
    )

    assert approved.id not in {
        requirement.id for requirement in requirements
    }


# --------------------------------------------------
# Counting and dashboard statistics
# --------------------------------------------------


def test_count_requirements_by_document(
    requirement_repository,
    sample_document,
):

    requirement_repository.add_many([
        create_requirement(sample_document.id)
        for _ in range(3)
    ])

    assert requirement_repository.count_by_document(
        sample_document.id
    ) == 3


def test_count_requirements_by_project(
    rfp_repository,
    requirement_repository,
    sample_project,
    sample_document,
):

    second_document = rfp_repository.add(
        create_rfp_document(sample_project.id)
    )

    requirement_repository.add_many([
        create_requirement(sample_document.id),
        create_requirement(sample_document.id),
        create_requirement(second_document.id),
    ])

    assert requirement_repository.count_by_project(
        sample_project.id
    ) == 3


def test_priority_summary(
    requirement_repository,
    sample_project,
    sample_document,
):

    priorities = [
        "mandatory",
        "mandatory",
        "preferred",
        "optional",
    ]

    requirement_repository.add_many([
        create_requirement(
            sample_document.id,
            priority=priority,
        )
        for priority in priorities
    ])

    summary = requirement_repository.get_priority_summary(
        sample_project.id
    )

    assert summary == {
        "mandatory": 2,
        "preferred": 1,
        "optional": 1,
        "unspecified": 0,
    }


# --------------------------------------------------
# Search and project isolation
# --------------------------------------------------


def test_search_requirements(
    requirement_repository,
    sample_project,
    sample_requirement,
):

    requirements = requirement_repository.search(
        sample_project.id,
        "500 TB",
    )

    assert sample_requirement.id in {
        requirement.id for requirement in requirements
    }


def test_empty_search_rejected(
    requirement_repository,
    sample_project,
):

    with pytest.raises(ValueError):

        requirement_repository.search(
            sample_project.id,
            "   ",
        )


def test_project_requirement_isolation(
    project_repository,
    rfp_repository,
    requirement_repository,
    sample_project,
    sample_requirement,
):

    second_project = project_repository.add(
        Project(
            name="Independent Customer RFP",
            customer_name="Independent Customer",
        )
    )

    second_document = rfp_repository.add(
        create_rfp_document(second_project.id)
    )

    second_requirement = requirement_repository.add(
        create_requirement(second_document.id)
    )

    requirements = requirement_repository.get_by_project(
        sample_project.id
    )

    requirement_ids = {
        requirement.id for requirement in requirements
    }

    assert sample_requirement.id in requirement_ids
    assert second_requirement.id not in requirement_ids


# --------------------------------------------------
# Pagination
# --------------------------------------------------


def test_requirement_pagination(
    requirement_repository,
    sample_document,
):

    requirement_repository.add_many([
        create_requirement(
            sample_document.id,
            requirement_number=f"REQ-{index:03d}",
        )
        for index in range(1, 4)
    ])

    first_page = requirement_repository.get_by_document(
        sample_document.id,
        offset=0,
        limit=2,
    )

    second_page = requirement_repository.get_by_document(
        sample_document.id,
        offset=2,
        limit=2,
    )

    assert len(first_page) == 2
    assert len(second_page) == 1

    assert {
        requirement.id for requirement in first_page
    }.isdisjoint({
        requirement.id for requirement in second_page
    })


def test_invalid_pagination(
    requirement_repository,
    sample_document,
):

    with pytest.raises(ValueError):

        requirement_repository.get_by_document(
            sample_document.id,
            offset=-1,
            limit=10,
        )
