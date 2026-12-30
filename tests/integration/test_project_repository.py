
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from backend.models import Project
from backend.repositories import ProjectRepository


pytestmark = pytest.mark.integration


@pytest.fixture
def project_repository(
    db_session: Session,
) -> ProjectRepository:

    return ProjectRepository(db_session)


@pytest.fixture
def sample_project(
    project_repository: ProjectRepository,
) -> Project:

    project = Project(
        name="Enterprise Storage Modernization",
        customer_name="Test Enterprise Bank",
        rfp_reference=f"RFP-{uuid4().hex[:12]}",
        description="Enterprise storage infrastructure procurement",
    )

    return project_repository.add(project)


def test_create_project(
    project_repository,
    sample_project,
):

    assert sample_project.id is not None

    assert sample_project.name == (
        "Enterprise Storage Modernization"
    )

    assert sample_project.created_at is not None

    assert project_repository.exists(sample_project.id)


def test_default_project_status(sample_project):

    assert sample_project.status == "draft"


def test_get_project_by_id(
    project_repository,
    sample_project,
):

    project = project_repository.get_by_id(
        sample_project.id
    )

    assert project is not None
    assert project.id == sample_project.id


def test_get_nonexistent_project(project_repository):

    project = project_repository.get_by_id(uuid4())

    assert project is None


def test_get_projects_by_customer(
    project_repository,
    sample_project,
):

    projects = project_repository.get_by_customer(
        "Test Enterprise Bank"
    )

    assert sample_project.id in {
        project.id for project in projects
    }


def test_get_projects_by_status(
    project_repository,
    sample_project,
):

    projects = project_repository.get_by_status("draft")

    assert sample_project.id in {
        project.id for project in projects
    }

    assert all(
        project.status == "draft"
        for project in projects
    )


def test_get_project_by_rfp_reference(
    project_repository,
    sample_project,
):

    projects = project_repository.get_by_rfp_reference(
        sample_project.rfp_reference
    )

    assert sample_project.id in {
        project.id for project in projects
    }


def test_search_projects(
    project_repository,
    sample_project,
):

    projects = project_repository.search(
        "Storage Modernization"
    )

    assert sample_project.id in {
        project.id for project in projects
    }


def test_update_project_status(
    project_repository,
    sample_project,
):

    updated_project = project_repository.update_status(
        sample_project.id,
        "in_progress",
    )

    assert updated_project is not None
    assert updated_project.status == "in_progress"

    retrieved_project = project_repository.get_by_id(
        sample_project.id
    )

    assert retrieved_project.status == "in_progress"


def test_invalid_project_status(
    project_repository,
    sample_project,
):

    with pytest.raises(ValueError):

        project_repository.update_status(
            sample_project.id,
            "invalid_status",
        )


def test_update_nonexistent_project(project_repository):

    result = project_repository.update_status(
        uuid4(),
        "completed",
    )

    assert result is None


def test_count_projects(project_repository):

    initial_count = project_repository.count()

    project_repository.add(
        Project(
            name="Count Test Project",
            customer_name="Test Customer",
        )
    )

    assert project_repository.count() == initial_count + 1


def test_project_pagination(project_repository):

    for index in range(3):

        project_repository.add(
            Project(
                name=f"Pagination Project {index}",
                customer_name="Pagination Test Customer",
            )
        )

    first_page = project_repository.get_all(
        offset=0,
        limit=2,
    )

    second_page = project_repository.get_all(
        offset=2,
        limit=2,
    )

    assert len(first_page) == 2
    assert len(second_page) >= 1

    first_page_ids = {
        project.id for project in first_page
    }

    second_page_ids = {
        project.id for project in second_page
    }

    assert first_page_ids.isdisjoint(second_page_ids)


def test_invalid_pagination(project_repository):

    with pytest.raises(ValueError):

        project_repository.get_all(
            offset=-1,
            limit=10,
        )


def test_get_recent_projects(
    project_repository,
    sample_project,
):

    projects = project_repository.get_recent_projects(
        limit=10
    )

    assert sample_project.id in {
        project.id for project in projects
    }

    assert len(projects) <= 10
