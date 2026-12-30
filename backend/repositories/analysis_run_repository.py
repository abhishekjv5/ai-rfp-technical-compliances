
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.models.analysis_run import AnalysisRun
from backend.repositories.base_repository import BaseRepository


class AnalysisRunRepository(BaseRepository[AnalysisRun]):
    """
    Repository for managing technical compliance
    analysis execution and progress tracking.
    """

    VALID_STATUSES = {
        "pending",
        "running",
        "completed",
        "failed",
        "cancelled"
    }

    def __init__(self, session: Session) -> None:
        super().__init__(AnalysisRun, session)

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

    def get_by_project(
        self,
        project_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[AnalysisRun]:

        self._validate_pagination(offset, limit)

        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.project_id == project_id
            )
            .order_by(
                AnalysisRun.created_at.desc(),
                AnalysisRun.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_product(
        self,
        product_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[AnalysisRun]:

        self._validate_pagination(offset, limit)

        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.product_id == product_id
            )
            .order_by(
                AnalysisRun.created_at.desc(),
                AnalysisRun.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_project_and_product(
        self,
        project_id: UUID,
        product_id: UUID,
        offset: int = 0,
        limit: int = 100
    ) -> list[AnalysisRun]:

        self._validate_pagination(offset, limit)

        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.project_id == project_id,
                AnalysisRun.product_id == product_id
            )
            .order_by(
                AnalysisRun.created_at.desc(),
                AnalysisRun.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_by_status(
        self,
        project_id: UUID,
        status: str,
        offset: int = 0,
        limit: int = 100
    ) -> list[AnalysisRun]:

        self._validate_pagination(offset, limit)

        if status not in self.VALID_STATUSES:
            raise ValueError("Invalid analysis status.")

        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.project_id == project_id,
                AnalysisRun.status == status
            )
            .order_by(
                AnalysisRun.created_at.desc(),
                AnalysisRun.id
            )
            .offset(offset)
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_latest_run(
        self,
        project_id: UUID,
        product_id: UUID
    ) -> AnalysisRun | None:

        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.project_id == project_id,
                AnalysisRun.product_id == product_id
            )
            .order_by(
                AnalysisRun.created_at.desc(),
                AnalysisRun.id
            )
            .limit(1)
        )

        return self.session.scalars(statement).first()

    def get_pending_runs(
        self,
        limit: int = 100
    ) -> list[AnalysisRun]:

        self._validate_pagination(0, limit)

        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.status == "pending"
            )
            .order_by(
                AnalysisRun.created_at.asc(),
                AnalysisRun.id
            )
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def get_running_runs(
        self,
        limit: int = 100
    ) -> list[AnalysisRun]:

        self._validate_pagination(0, limit)

        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.status == "running"
            )
            .order_by(
                AnalysisRun.started_at.asc(),
                AnalysisRun.id
            )
            .limit(limit)
        )

        return list(
            self.session.scalars(statement).all()
        )

    def count_by_project(
        self,
        project_id: UUID
    ) -> int:

        statement = (
            select(func.count())
            .select_from(AnalysisRun)
            .where(
                AnalysisRun.project_id == project_id
            )
        )

        return self.session.execute(
            statement
        ).scalar_one()

    def get_status_summary(
        self,
        project_id: UUID
    ) -> dict[str, int]:

        statement = (
            select(
                AnalysisRun.status,
                func.count(AnalysisRun.id)
            )
            .where(
                AnalysisRun.project_id == project_id
            )
            .group_by(AnalysisRun.status)
        )

        summary = {
            "pending": 0,
            "running": 0,
            "completed": 0,
            "failed": 0,
            "cancelled": 0
        }

        for status, count in self.session.execute(statement):
            summary[status] = count

        return summary

    def _get_for_update(
        self,
        run_id: UUID
    ) -> AnalysisRun | None:

        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.id == run_id
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        return self.session.scalars(
            statement
        ).one_or_none()

    def start_run(
        self,
        run_id: UUID,
        total_requirements: int
    ) -> AnalysisRun | None:

        if total_requirements <= 0:
            raise ValueError(
                "Analysis must contain at least one requirement."
            )

        run = self._get_for_update(run_id)

        if run is None:
            return None

        if run.status != "pending":
            raise ValueError(
                "Only pending analysis runs can be started."
            )

        run.status = "running"
        run.total_requirements = total_requirements
        run.processed_requirements = 0
        run.started_at = datetime.now(timezone.utc)
        run.completed_at = None
        run.error_message = None

        self.session.flush()

        return run

    def update_progress(
        self,
        run_id: UUID,
        processed_requirements: int
    ) -> AnalysisRun | None:

        run = self._get_for_update(run_id)

        if run is None:
            return None

        if run.status != "running":
            raise ValueError(
                "Only running analyses can be updated."
            )

        if not 0 <= processed_requirements <= run.total_requirements:
            raise ValueError(
                "Invalid processed requirement count."
            )

        if processed_requirements < run.processed_requirements:
            raise ValueError(
                "Analysis progress cannot decrease."
            )

        run.processed_requirements = processed_requirements

        self.session.flush()

        return run

    def complete_run(
        self,
        run_id: UUID
    ) -> AnalysisRun | None:

        run = self._get_for_update(run_id)

        if run is None:
            return None

        if run.status != "running":
            raise ValueError(
                "Only running analyses can be completed."
            )

        if run.processed_requirements != run.total_requirements:
            raise ValueError(
                "All requirements must be processed "
                "before completing the analysis."
            )

        run.status = "completed"
        run.completed_at = datetime.now(timezone.utc)
        run.error_message = None

        self.session.flush()

        return run

    def fail_run(
        self,
        run_id: UUID,
        error_message: str
    ) -> AnalysisRun | None:

        if not error_message.strip():
            raise ValueError(
                "An error message is required."
            )

        run = self._get_for_update(run_id)

        if run is None:
            return None

        if run.status != "running":
            raise ValueError(
                "Only running analyses can be marked as failed."
            )

        run.status = "failed"
        run.error_message = error_message.strip()
        run.completed_at = datetime.now(timezone.utc)

        self.session.flush()

        return run

    def cancel_run(
        self,
        run_id: UUID
    ) -> AnalysisRun | None:

        run = self._get_for_update(run_id)

        if run is None:
            return None

        if run.status not in {"pending", "running"}:
            raise ValueError(
                "Only pending or running analyses "
                "can be cancelled."
            )

        run.status = "cancelled"

        if run.started_at is not None:
            run.completed_at = datetime.now(timezone.utc)
        else:
            run.completed_at = None

        self.session.flush()

        return run
