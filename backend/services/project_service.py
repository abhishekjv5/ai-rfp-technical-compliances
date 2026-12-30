
from collections.abc import Callable
from uuid import UUID

from sqlalchemy.orm import Session

from backend.core.exceptions import (
    InvalidStateError,
    ResourceNotFoundError,
    ValidationError,
)

from backend.core.logging_config import get_logger

from backend.database.transaction import (
    TransactionManager,
)

from backend.models.project import Project

from backend.repositories.project_repository import (
    ProjectRepository,
)

from backend.schemas.project import (
    ProjectCreate,
    ProjectUpdate,
    ProjectStatus,
    ProjectStatusUpdate,
    ProjectResponse,
    ProjectListResponse,
    ProjectStatusSummary,
)


logger = get_logger(__name__)


class ProjectService:
    """Manage customer projects and their lifecycle."""

    ALLOWED_TRANSITIONS = {
        "draft": {
            "in_progress",
            "archived",
        },
        "in_progress": {
            "completed",
            "archived",
        },
        "completed": {
            "in_progress",
            "archived",
        },
        "archived": {
            "draft",
        },
    }

    def __init__(
        self,
        session_factory: Callable[[], Session] | None = None,
    ) -> None:

        self.transaction_manager = TransactionManager(
            session_factory=session_factory,
        )

    # --------------------------------------------------
    # Internal validation helpers
    # --------------------------------------------------

    @staticmethod
    def _validate_project_id(
        project_id: UUID,
    ) -> None:

        if not isinstance(project_id, UUID):

            raise ValidationError(
                "Project ID must be a valid UUID."
            )

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
    ) -> None:

        if type(offset) is not int or offset < 0:

            raise ValidationError(
                "Offset must be a non-negative integer."
            )

        if type(limit) is not int or not 1 <= limit <= 1000:

            raise ValidationError(
                "Limit must be between 1 and 1000."
            )

    @staticmethod
    def _validate_text(
        value: str,
        field_name: str,
        max_length: int,
    ) -> str:

        if not isinstance(value, str):

            raise ValidationError(
                f"{field_name} must be a string."
            )

        value = value.strip()

        if not value:

            raise ValidationError(
                f"{field_name} cannot be empty."
            )

        if len(value) > max_length:

            raise ValidationError(
                f"{field_name} exceeds the permitted length."
            )

        return value

    def _get_required_project(
        self,
        repository: ProjectRepository,
        project_id: UUID,
        for_update: bool = False,
    ) -> Project:

        self._validate_project_id(
            project_id
        )

        if for_update:

            project = repository.get_for_update(
                project_id
            )

        else:

            project = repository.get_by_id(
                project_id
            )

        if project is None:

            raise ResourceNotFoundError(
                "The requested project was not found."
            )

        return project

    @staticmethod
    def _build_list_response(
        projects: list[Project],
        total: int,
        offset: int,
        limit: int,
    ) -> ProjectListResponse:

        return ProjectListResponse(
            items=[
                ProjectResponse.model_validate(project)
                for project in projects
            ],
            total=total,
            offset=offset,
            limit=limit,
        )

    # --------------------------------------------------
    # Create project
    # --------------------------------------------------

    def create_project(
        self,
        data: ProjectCreate,
    ) -> ProjectResponse:

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            project = Project(
                name=data.name,
                customer_name=data.customer_name,
                rfp_reference=data.rfp_reference,
                description=data.description,
                status="draft",
            )

            repository.add(project)

            repository.refresh(project)

            response = ProjectResponse.model_validate(
                project
            )

        logger.info(
            "Project created successfully: project_id=%s",
            response.id,
        )

        return response

    # --------------------------------------------------
    # Retrieve project
    # --------------------------------------------------

    def get_project(
        self,
        project_id: UUID,
    ) -> ProjectResponse:

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            project = self._get_required_project(
                repository,
                project_id,
            )

            return ProjectResponse.model_validate(
                project
            )

    # --------------------------------------------------
    # List projects
    # --------------------------------------------------

    def list_projects(
        self,
        offset: int = 0,
        limit: int = 100,
    ) -> ProjectListResponse:

        self._validate_pagination(
            offset,
            limit,
        )

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            projects = repository.get_all(
                offset=offset,
                limit=limit,
            )

            total = repository.count()

            return self._build_list_response(
                projects,
                total,
                offset,
                limit,
            )

    # --------------------------------------------------
    # Update project
    # --------------------------------------------------

    def update_project(
        self,
        project_id: UUID,
        data: ProjectUpdate,
    ) -> ProjectResponse:

        changes = data.model_dump(
            exclude_unset=True
        )

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            project = self._get_required_project(
                repository,
                project_id,
                for_update=True,
            )

            if project.status == "archived":

                raise InvalidStateError(
                    "Archived projects must be restored "
                    "before they can be edited."
                )

            for field_name, value in changes.items():

                setattr(
                    project,
                    field_name,
                    value,
                )

            session.flush()

            repository.refresh(project)

            response = ProjectResponse.model_validate(
                project
            )

        logger.info(
            "Project updated successfully: project_id=%s",
            project_id,
        )

        return response

    # --------------------------------------------------
    # Search projects
    # --------------------------------------------------

    def search_projects(
        self,
        keyword: str,
        offset: int = 0,
        limit: int = 100,
    ) -> ProjectListResponse:

        keyword = self._validate_text(
            keyword,
            "Search keyword",
            255,
        )

        self._validate_pagination(
            offset,
            limit,
        )

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            projects = repository.search(
                keyword=keyword,
                offset=offset,
                limit=limit,
            )

            total = repository.count_search_results(
                keyword
            )

            return self._build_list_response(
                projects,
                total,
                offset,
                limit,
            )

    # --------------------------------------------------
    # Retrieve projects by customer
    # --------------------------------------------------

    def get_projects_by_customer(
        self,
        customer_name: str,
        offset: int = 0,
        limit: int = 100,
    ) -> ProjectListResponse:

        customer_name = self._validate_text(
            customer_name,
            "Customer name",
            255,
        )

        self._validate_pagination(
            offset,
            limit,
        )

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            projects = repository.get_by_customer(
                customer_name=customer_name,
                offset=offset,
                limit=limit,
            )

            total = repository.count_by_customer(
                customer_name
            )

            return self._build_list_response(
                projects,
                total,
                offset,
                limit,
            )

    # --------------------------------------------------
    # Retrieve projects by status
    # --------------------------------------------------

    def get_projects_by_status(
        self,
        status: ProjectStatus,
        offset: int = 0,
        limit: int = 100,
    ) -> ProjectListResponse:

        if status not in self.ALLOWED_TRANSITIONS:

            raise ValidationError(
                "Invalid project status."
            )

        self._validate_pagination(
            offset,
            limit,
        )

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            projects = repository.get_by_status(
                status=status,
                offset=offset,
                limit=limit,
            )

            total = repository.count_by_status(
                status
            )

            return self._build_list_response(
                projects,
                total,
                offset,
                limit,
            )

    # --------------------------------------------------
    # Retrieve projects by RFP reference
    # --------------------------------------------------

    def get_projects_by_rfp_reference(
        self,
        rfp_reference: str,
        offset: int = 0,
        limit: int = 100,
    ) -> ProjectListResponse:

        rfp_reference = self._validate_text(
            rfp_reference,
            "RFP reference",
            100,
        )

        self._validate_pagination(
            offset,
            limit,
        )

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            projects = repository.get_by_rfp_reference(
                rfp_reference=rfp_reference,
                offset=offset,
                limit=limit,
            )

            total = repository.count_by_rfp_reference(
                rfp_reference
            )

            return self._build_list_response(
                projects,
                total,
                offset,
                limit,
            )

    # --------------------------------------------------
    # Retrieve recent projects
    # --------------------------------------------------

    def get_recent_projects(
        self,
        limit: int = 10,
    ) -> list[ProjectResponse]:

        self._validate_pagination(
            offset=0,
            limit=limit,
        )

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            projects = repository.get_recent_projects(
                limit=limit
            )

            return [
                ProjectResponse.model_validate(project)
                for project in projects
            ]

    # --------------------------------------------------
    # Dashboard status summary
    # --------------------------------------------------

    def get_status_summary(
        self,
    ) -> ProjectStatusSummary:

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            summary = repository.get_status_summary()

            return ProjectStatusSummary(
                **summary
            )

    # --------------------------------------------------
    # Change project status
    # --------------------------------------------------

    def change_status(
        self,
        project_id: UUID,
        data: ProjectStatusUpdate,
    ) -> ProjectResponse:

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            project = self._get_required_project(
                repository,
                project_id,
                for_update=True,
            )

            current_status = project.status

            new_status = data.status

            if current_status == new_status:

                return ProjectResponse.model_validate(
                    project
                )

            allowed_statuses = (
                self.ALLOWED_TRANSITIONS[current_status]
            )

            if new_status not in allowed_statuses:

                raise InvalidStateError(
                    f"Project cannot transition from "
                    f"'{current_status}' to '{new_status}'."
                )

            project.status = new_status

            session.flush()

            repository.refresh(project)

            response = ProjectResponse.model_validate(
                project
            )

        logger.info(
            "Project status changed: "
            "project_id=%s previous_status=%s new_status=%s",
            project_id,
            current_status,
            new_status,
        )

        return response

    # --------------------------------------------------
    # Archive project
    # --------------------------------------------------

    def archive_project(
        self,
        project_id: UUID,
    ) -> ProjectResponse:

        return self.change_status(
            project_id=project_id,
            data=ProjectStatusUpdate(
                status="archived",
            ),
        )

    # --------------------------------------------------
    # Restore archived project
    # --------------------------------------------------

    def restore_project(
        self,
        project_id: UUID,
    ) -> ProjectResponse:

        with self.transaction_manager.transaction() as session:

            repository = ProjectRepository(
                session
            )

            project = self._get_required_project(
                repository,
                project_id,
                for_update=True,
            )

            if project.status != "archived":

                raise InvalidStateError(
                    "Only archived projects can be restored."
                )

            project.status = "draft"

            session.flush()

            repository.refresh(project)

            response = ProjectResponse.model_validate(
                project
            )

        logger.info(
            "Project restored successfully: project_id=%s",
            project_id,
        )

        return response
