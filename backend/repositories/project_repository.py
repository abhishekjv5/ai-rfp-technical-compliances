
from uuid import UUID

from sqlalchemy import select, or_, func
from sqlalchemy.orm import Session

from backend.models.project import Project
from backend.repositories.base_repository import BaseRepository


class ProjectRepository(BaseRepository[Project]):
    """
    Repository for managing customer RFP projects.
    """

    VALID_STATUSES = {
        "draft",
        "in_progress",
        "completed",
        "archived",
    }

    def __init__(self, session: Session) -> None:

        super().__init__(Project, session)

    # ==================================================
    # Internal validation and filtering helpers
    # ==================================================

    @staticmethod
    def _validate_pagination(
        offset: int,
        limit: int,
    ) -> None:

        if offset < 0:

            raise ValueError(
                "Offset cannot be negative."
            )

        if not 1 <= limit <= 1000:

            raise ValueError(
                "Limit must be between 1 and 1000."
            )

    @staticmethod
    def _customer_filter(customer_name: str):

        escaped_name = (
            customer_name.strip()
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )

        return Project.customer_name.ilike(
            escaped_name,
            escape="\\",
        )

    @staticmethod
    def _search_filter(keyword: str):

        keyword = keyword.strip()

        if not keyword:

            raise ValueError(
                "Search keyword cannot be empty."
            )

        return or_(
            Project.name.icontains(
                keyword,
                autoescape=True,
            ),
            Project.customer_name.icontains(
                keyword,
                autoescape=True,
            ),
            Project.rfp_reference.icontains(
                keyword,
                autoescape=True,
            ),
            Project.description.icontains(
                keyword,
                autoescape=True,
            ),
        )

    # ==================================================
    # Retrieve projects by customer
    # ==================================================

    def get_by_customer(
        self,
        customer_name: str,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Project]:

        self._validate_pagination(offset, limit)

        statement = (
            select(Project)
            .where(
                self._customer_filter(customer_name)
            )
            .order_by(
                Project.created_at.desc(),
                Project.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    # ==================================================
    # Retrieve projects by status
    # ==================================================

    def get_by_status(
        self,
        status: str,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Project]:

        self._validate_pagination(offset, limit)

        if status not in self.VALID_STATUSES:

            raise ValueError(
                "Invalid project status."
            )

        statement = (
            select(Project)
            .where(Project.status == status)
            .order_by(
                Project.created_at.desc(),
                Project.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    # ==================================================
    # Retrieve projects by RFP reference
    # ==================================================

    def get_by_rfp_reference(
        self,
        rfp_reference: str,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Project]:

        self._validate_pagination(offset, limit)

        statement = (
            select(Project)
            .where(
                Project.rfp_reference
                == rfp_reference.strip()
            )
            .order_by(
                Project.created_at.desc(),
                Project.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    # ==================================================
    # Search projects
    # ==================================================

    def search(
        self,
        keyword: str,
        offset: int = 0,
        limit: int = 100,
    ) -> list[Project]:

        self._validate_pagination(offset, limit)

        statement = (
            select(Project)
            .where(
                self._search_filter(keyword)
            )
            .order_by(
                Project.created_at.desc(),
                Project.id,
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    # ==================================================
    # Update project status
    # ==================================================

    def update_status(
        self,
        project_id: UUID,
        status: str,
    ) -> Project | None:

        if status not in self.VALID_STATUSES:

            raise ValueError(
                "Invalid project status."
            )

        project = self.get_by_id(project_id)

        if project is None:

            return None

        project.status = status

        self.session.flush()

        return project

    # ==================================================
    # Retrieve recent projects
    # ==================================================

    def get_recent_projects(
        self,
        limit: int = 10,
    ) -> list[Project]:

        self._validate_pagination(0, limit)

        statement = (
            select(Project)
            .order_by(
                Project.created_at.desc(),
                Project.id,
            )
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    # ==================================================
    # Retrieve project with row-level lock
    # ==================================================

    def get_for_update(
        self,
        project_id: UUID,
    ) -> Project | None:

        statement = (
            select(Project)
            .where(Project.id == project_id)
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        return self.session.execute(
            statement
        ).scalar_one_or_none()

    # ==================================================
    # Count projects by status
    # ==================================================

    def count_by_status(
        self,
        status: str,
    ) -> int:

        if status not in self.VALID_STATUSES:

            raise ValueError(
                "Invalid project status."
            )

        statement = (
            select(func.count())
            .select_from(Project)
            .where(Project.status == status)
        )

        return self.session.execute(
            statement
        ).scalar_one()

    # ==================================================
    # Count projects by customer
    # ==================================================

    def count_by_customer(
        self,
        customer_name: str,
    ) -> int:

        statement = (
            select(func.count())
            .select_from(Project)
            .where(
                self._customer_filter(customer_name)
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    # ==================================================
    # Count projects by RFP reference
    # ==================================================

    def count_by_rfp_reference(
        self,
        rfp_reference: str,
    ) -> int:

        statement = (
            select(func.count())
            .select_from(Project)
            .where(
                Project.rfp_reference
                == rfp_reference.strip()
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    # ==================================================
    # Count matching search results
    # ==================================================

    def count_search_results(
        self,
        keyword: str,
    ) -> int:

        statement = (
            select(func.count())
            .select_from(Project)
            .where(
                self._search_filter(keyword)
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    # ==================================================
    # Project status summary
    # ==================================================

    def get_status_summary(self) -> dict[str, int]:

        summary = {
            "draft": 0,
            "in_progress": 0,
            "completed": 0,
            "archived": 0,
        }

        statement = (
            select(
                Project.status,
                func.count(Project.id),
            )
            .group_by(Project.status)
        )

        rows = self.session.execute(
            statement
        ).all()

        for status, count in rows:

            summary[status] = count

        return summary
