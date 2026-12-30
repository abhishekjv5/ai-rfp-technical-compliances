
from uuid import uuid4

import pytest

from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from backend.core.exceptions import (
    DatabaseOperationError,
    InvalidStateError,
    ResourceNotFoundError,
    ValidationError,
)

from backend.models.project import Project

from backend.repositories.project_repository import (
    ProjectRepository,
)

from backend.schemas.project import (
    ProjectCreate,
    ProjectUpdate,
    ProjectStatusUpdate,
    ProjectResponse,
)

from backend.services.project_service import (
    ProjectService,
)


pytestmark = pytest.mark.integration


# ==================================================
# Fixtures
# ==================================================


@pytest.fixture
def project_service(test_session_factory):

    return ProjectService(
        session_factory=test_session_factory,
    )


@pytest.fixture
def project_data():

    return ProjectCreate(
        name="Enterprise Storage Modernization",
        customer_name=f"Customer {uuid4().hex}",
        rfp_reference=f"RFP-{uuid4().hex}",
        description="Enterprise storage procurement.",
    )


@pytest.fixture
def created_project(
    project_service,
    project_data,
):

    return project_service.create_project(
        project_data
    )


# ==================================================
# Project creation and retrieval
# ==================================================


def test_create_project(
    project_service,
    project_data,
):

    project = project_service.create_project(
        project_data
    )

    assert isinstance(project, ProjectResponse)

    assert project.id is not None

    assert project.name == project_data.name

    assert (
        project.customer_name
        == project_data.customer_name
    )

    assert (
        project.rfp_reference
        == project_data.rfp_reference
    )

    assert project.status == "draft"

    assert project.created_at is not None


def test_create_project_persisted(
    project_service,
    project_data,
    test_session_factory,
):

    project = project_service.create_project(
        project_data
    )

    with test_session_factory() as session:

        record = session.get(
            Project,
            project.id,
        )

        assert record is not None

        assert record.name == project.name

        assert record.status == "draft"


def test_create_project_with_optional_fields(
    project_service,
):

    project = project_service.create_project(
        ProjectCreate(
            name="Backup Infrastructure",
            customer_name="Test Customer",
        )
    )

    assert project.rfp_reference is None

    assert project.description is None


def test_get_project(
    project_service,
    created_project,
):

    result = project_service.get_project(
        created_project.id
    )

    assert result == created_project


def test_get_missing_project(project_service):

    with pytest.raises(ResourceNotFoundError):

        project_service.get_project(
            uuid4()
        )


def test_invalid_project_id(project_service):

    with pytest.raises(ValidationError):

        project_service.get_project(
            "invalid-uuid"
        )


# ==================================================
# Project update tests
# ==================================================


def test_update_project_name(
    project_service,
    created_project,
):

    result = project_service.update_project(
        created_project.id,
        ProjectUpdate(
            name="Updated Storage Project",
        ),
    )

    assert result.name == "Updated Storage Project"

    assert (
        result.customer_name
        == created_project.customer_name
    )

    assert (
        result.rfp_reference
        == created_project.rfp_reference
    )


def test_update_multiple_fields(
    project_service,
    created_project,
):

    result = project_service.update_project(
        created_project.id,
        ProjectUpdate(
            name="Updated Project",
            customer_name="Updated Customer",
            description="Updated technical scope.",
        ),
    )

    assert result.name == "Updated Project"

    assert result.customer_name == "Updated Customer"

    assert result.description == "Updated technical scope."


def test_clear_optional_fields(
    project_service,
    created_project,
):

    result = project_service.update_project(
        created_project.id,
        ProjectUpdate(
            rfp_reference=None,
            description=None,
        ),
    )

    assert result.rfp_reference is None

    assert result.description is None

    assert result.name == created_project.name


def test_update_missing_project(project_service):

    with pytest.raises(ResourceNotFoundError):

        project_service.update_project(
            uuid4(),
            ProjectUpdate(
                name="Updated Project",
            ),
        )


def test_archived_project_cannot_be_updated(
    project_service,
    created_project,
):

    project_service.archive_project(
        created_project.id
    )

    with pytest.raises(InvalidStateError):

        project_service.update_project(
            created_project.id,
            ProjectUpdate(
                name="Invalid Modification",
            ),
        )

    result = project_service.get_project(
        created_project.id
    )

    assert result.name == created_project.name

    assert result.status == "archived"


# ==================================================
# Pagination tests
# ==================================================


def test_list_projects(
    project_service,
    created_project,
):

    result = project_service.list_projects(
        offset=0,
        limit=1000,
    )

    assert result.total >= 1

    assert created_project.id in {
        project.id
        for project in result.items
    }


def test_project_pagination(project_service):

    customer = f"Pagination {uuid4().hex}"

    for index in range(3):

        project_service.create_project(
            ProjectCreate(
                name=f"Project {index}",
                customer_name=customer,
            )
        )

    first_page = project_service.get_projects_by_customer(
        customer,
        offset=0,
        limit=2,
    )

    second_page = project_service.get_projects_by_customer(
        customer,
        offset=2,
        limit=2,
    )

    assert first_page.total == 3

    assert len(first_page.items) == 2

    assert first_page.has_more is True

    assert second_page.total == 3

    assert len(second_page.items) == 1

    assert second_page.has_more is False

    first_ids = {
        project.id
        for project in first_page.items
    }

    second_ids = {
        project.id
        for project in second_page.items
    }

    assert first_ids.isdisjoint(second_ids)


@pytest.mark.parametrize(
    "offset,limit",
    [
        (-1, 10),
        (0, 0),
        (0, 1001),
        (0, -1),
        (True, 10),
        (0, True),
    ],
)
def test_invalid_pagination(
    project_service,
    offset,
    limit,
):

    with pytest.raises(ValidationError):

        project_service.list_projects(
            offset=offset,
            limit=limit,
        )


# ==================================================
# Search and filtering tests
# ==================================================


def test_search_by_project_name(project_service):

    unique_name = f"Storage-{uuid4().hex}"

    project = project_service.create_project(
        ProjectCreate(
            name=unique_name,
            customer_name="Test Customer",
        )
    )

    result = project_service.search_projects(
        unique_name.upper()
    )

    assert result.total == 1

    assert result.items[0].id == project.id


def test_search_by_rfp_reference(
    project_service,
    created_project,
):

    result = project_service.search_projects(
        created_project.rfp_reference
    )

    assert result.total == 1

    assert result.items[0].id == created_project.id


def test_search_no_matching_projects(project_service):

    result = project_service.search_projects(
        uuid4().hex
    )

    assert result.total == 0

    assert result.items == []

    assert result.has_more is False


def test_empty_search_rejected(project_service):

    with pytest.raises(ValidationError):

        project_service.search_projects("   ")


def test_filter_by_customer(
    project_service,
    created_project,
):

    result = project_service.get_projects_by_customer(
        created_project.customer_name.upper()
    )

    assert result.total == 1

    assert result.items[0].id == created_project.id


def test_customer_wildcards_are_literal(project_service):

    prefix = uuid4().hex

    literal_customer = f"{prefix}_100%"

    expected = project_service.create_project(
        ProjectCreate(
            name="Literal Customer Project",
            customer_name=literal_customer,
        )
    )

    project_service.create_project(
        ProjectCreate(
            name="Other Customer Project",
            customer_name=f"{prefix}X100ABC",
        )
    )

    result = project_service.get_projects_by_customer(
        literal_customer
    )

    assert result.total == 1

    assert result.items[0].id == expected.id


def test_filter_by_rfp_reference(
    project_service,
    created_project,
):

    result = project_service.get_projects_by_rfp_reference(
        created_project.rfp_reference
    )

    assert result.total == 1

    assert result.items[0].id == created_project.id


def test_filter_by_status(
    project_service,
    created_project,
):

    project_service.change_status(
        created_project.id,
        ProjectStatusUpdate(
            status="in_progress",
        ),
    )

    result = project_service.get_projects_by_status(
        "in_progress",
        limit=1000,
    )

    assert created_project.id in {
        project.id
        for project in result.items
    }

    assert all(
        project.status == "in_progress"
        for project in result.items
    )


def test_invalid_status_filter(project_service):

    with pytest.raises(ValidationError):

        project_service.get_projects_by_status(
            "deleted"
        )


def test_get_recent_projects(
    project_service,
    created_project,
):

    result = project_service.get_recent_projects(
        limit=1000
    )

    assert created_project.id in {
        project.id
        for project in result
    }


# ==================================================
# Project lifecycle tests
# ==================================================


def test_complete_project_lifecycle(
    project_service,
    created_project,
):

    project_id = created_project.id

    started = project_service.change_status(
        project_id,
        ProjectStatusUpdate(
            status="in_progress",
        ),
    )

    assert started.status == "in_progress"

    completed = project_service.change_status(
        project_id,
        ProjectStatusUpdate(
            status="completed",
        ),
    )

    assert completed.status == "completed"

    archived = project_service.archive_project(
        project_id
    )

    assert archived.status == "archived"

    restored = project_service.restore_project(
        project_id
    )

    assert restored.status == "draft"


def test_draft_cannot_be_completed_directly(
    project_service,
    created_project,
):

    with pytest.raises(InvalidStateError):

        project_service.change_status(
            created_project.id,
            ProjectStatusUpdate(
                status="completed",
            ),
        )

    result = project_service.get_project(
        created_project.id
    )

    assert result.status == "draft"


def test_reopen_completed_project(
    project_service,
    created_project,
):

    project_id = created_project.id

    project_service.change_status(
        project_id,
        ProjectStatusUpdate(
            status="in_progress",
        ),
    )

    project_service.change_status(
        project_id,
        ProjectStatusUpdate(
            status="completed",
        ),
    )

    result = project_service.change_status(
        project_id,
        ProjectStatusUpdate(
            status="in_progress",
        ),
    )

    assert result.status == "in_progress"


def test_archive_draft_project(
    project_service,
    created_project,
):

    result = project_service.archive_project(
        created_project.id
    )

    assert result.status == "archived"


def test_archive_is_idempotent(
    project_service,
    created_project,
):

    project_service.archive_project(
        created_project.id
    )

    result = project_service.archive_project(
        created_project.id
    )

    assert result.status == "archived"


def test_restore_non_archived_project_rejected(
    project_service,
    created_project,
):

    with pytest.raises(InvalidStateError):

        project_service.restore_project(
            created_project.id
        )


def test_restored_project_can_be_edited(
    project_service,
    created_project,
):

    project_service.archive_project(
        created_project.id
    )

    project_service.restore_project(
        created_project.id
    )

    result = project_service.update_project(
        created_project.id,
        ProjectUpdate(
            name="Restored Project",
        ),
    )

    assert result.name == "Restored Project"

    assert result.status == "draft"


# ==================================================
# Dashboard summary tests
# ==================================================


def test_project_status_summary(project_service):

    initial = project_service.get_status_summary()

    project = project_service.create_project(
        ProjectCreate(
            name="Summary Verification Project",
            customer_name="Test Customer",
        )
    )

    after_creation = project_service.get_status_summary()

    assert after_creation.draft == initial.draft + 1

    assert after_creation.total == initial.total + 1

    project_service.change_status(
        project.id,
        ProjectStatusUpdate(
            status="in_progress",
        ),
    )

    after_transition = project_service.get_status_summary()

    assert after_transition.draft == initial.draft

    assert (
        after_transition.in_progress
        == initial.in_progress + 1
    )

    assert after_transition.total == initial.total + 1


# ==================================================
# Transaction rollback tests
# ==================================================


def test_failed_update_rolls_back(
    project_service,
    created_project,
    monkeypatch,
):

    def fail_refresh(self, instance):

        raise RuntimeError(
            "Simulated failure after database flush"
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            ProjectRepository,
            "refresh",
            fail_refresh,
        )

        with pytest.raises(RuntimeError):

            project_service.update_project(
                created_project.id,
                ProjectUpdate(
                    name="This change must roll back",
                ),
            )

    result = project_service.get_project(
        created_project.id
    )

    assert result.name == created_project.name


def test_database_error_is_translated(
    project_service,
    created_project,
    monkeypatch,
):

    def fail_refresh(self, instance):

        self.session.execute(
            text("SELECT 1 / 0")
        )

    with monkeypatch.context() as patch:

        patch.setattr(
            ProjectRepository,
            "refresh",
            fail_refresh,
        )

        with pytest.raises(DatabaseOperationError):

            project_service.update_project(
                created_project.id,
                ProjectUpdate(
                    name="Database failure update",
                ),
            )

    result = project_service.get_project(
        created_project.id
    )

    assert result.name == created_project.name


# ==================================================
# Independent committed transaction verification
# ==================================================


def test_service_commit_visible_to_other_connection(
    test_engine,
):

    factory = sessionmaker(
        bind=test_engine,
        autoflush=False,
        expire_on_commit=False,
    )

    service = ProjectService(
        session_factory=factory,
    )

    reference = f"COMMIT-TEST-{uuid4().hex}"

    try:

        project = service.create_project(
            ProjectCreate(
                name="Committed Test Project",
                customer_name="Integration Test Customer",
                rfp_reference=reference,
            )
        )

        with test_engine.connect() as connection:

            statement = (
                select(Project.name)
                .where(Project.id == project.id)
            )

            name = connection.execute(
                statement
            ).scalar_one()

            assert name == "Committed Test Project"

    finally:

        with factory.begin() as session:

            records = session.scalars(
                select(Project).where(
                    Project.rfp_reference == reference
                )
            ).all()

            for record in records:

                session.delete(record)
