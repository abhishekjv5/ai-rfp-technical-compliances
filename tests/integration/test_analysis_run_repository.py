
from uuid import uuid4

import pytest

from backend.models import (
    Project,
    OEMProduct,
    AnalysisRun,
)

from backend.repositories import (
    ProjectRepository,
    OEMProductRepository,
    AnalysisRunRepository,
)


pytestmark = pytest.mark.integration


# --------------------------------------------------
# Fixtures and helper functions
# --------------------------------------------------


@pytest.fixture
def project_repository(db_session):
    return ProjectRepository(db_session)


@pytest.fixture
def product_repository(db_session):
    return OEMProductRepository(db_session)


@pytest.fixture
def analysis_repository(db_session):
    return AnalysisRunRepository(db_session)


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
def sample_product(product_repository):

    return product_repository.add(
        OEMProduct(
            manufacturer="Test Storage Manufacturer",
            model_name=f"Storage-{uuid4().hex[:12]}",
            category="Enterprise Storage",
        )
    )


def create_analysis_run(
    project_id,
    product_id,
    run_name=None,
):

    return AnalysisRun(
        project_id=project_id,
        product_id=product_id,
        run_name=run_name or f"Analysis-{uuid4().hex[:12]}",
    )


@pytest.fixture
def sample_run(
    analysis_repository,
    sample_project,
    sample_product,
):

    return analysis_repository.add(
        create_analysis_run(
            sample_project.id,
            sample_product.id,
        )
    )


@pytest.fixture
def running_run(
    analysis_repository,
    sample_run,
):

    return analysis_repository.start_run(
        sample_run.id,
        total_requirements=10,
    )


# --------------------------------------------------
# Creation and default values
# --------------------------------------------------


def test_create_analysis_run(
    sample_run,
    sample_project,
    sample_product,
):

    assert sample_run.id is not None
    assert sample_run.project_id == sample_project.id
    assert sample_run.product_id == sample_product.id
    assert sample_run.created_at is not None


def test_default_analysis_run_values(sample_run):

    assert sample_run.status == "pending"
    assert sample_run.total_requirements == 0
    assert sample_run.processed_requirements == 0
    assert sample_run.started_at is None
    assert sample_run.completed_at is None
    assert sample_run.error_message is None


def test_get_analysis_run_by_id(
    analysis_repository,
    sample_run,
):

    run = analysis_repository.get_by_id(
        sample_run.id
    )

    assert run is not None
    assert run.id == sample_run.id


def test_get_nonexistent_run(analysis_repository):

    assert analysis_repository.get_by_id(
        uuid4()
    ) is None


def test_multiple_runs_for_same_project_and_product(
    analysis_repository,
    sample_run,
):

    second_run = analysis_repository.add(
        create_analysis_run(
            sample_run.project_id,
            sample_run.product_id,
        )
    )

    assert second_run.id != sample_run.id


# --------------------------------------------------
# Retrieval and filtering
# --------------------------------------------------


def test_get_runs_by_project(
    analysis_repository,
    sample_project,
    sample_run,
):

    runs = analysis_repository.get_by_project(
        sample_project.id
    )

    assert sample_run.id in {
        run.id for run in runs
    }


def test_get_runs_by_product(
    analysis_repository,
    sample_product,
    sample_run,
):

    runs = analysis_repository.get_by_product(
        sample_product.id
    )

    assert sample_run.id in {
        run.id for run in runs
    }


def test_get_runs_by_project_and_product(
    analysis_repository,
    sample_run,
):

    runs = (
        analysis_repository.get_by_project_and_product(
            sample_run.project_id,
            sample_run.product_id,
        )
    )

    assert sample_run.id in {
        run.id for run in runs
    }


def test_get_latest_run(
    analysis_repository,
    sample_run,
):

    run = analysis_repository.get_latest_run(
        sample_run.project_id,
        sample_run.product_id,
    )

    assert run is not None
    assert run.id == sample_run.id


def test_get_latest_run_no_match(
    analysis_repository,
):

    assert analysis_repository.get_latest_run(
        uuid4(),
        uuid4(),
    ) is None


def test_get_runs_by_status(
    analysis_repository,
    sample_run,
):

    second_run = analysis_repository.add(
        create_analysis_run(
            sample_run.project_id,
            sample_run.product_id,
        )
    )

    analysis_repository.start_run(
        second_run.id,
        total_requirements=10,
    )

    runs = analysis_repository.get_by_status(
        sample_run.project_id,
        "pending",
    )

    run_ids = {run.id for run in runs}

    assert sample_run.id in run_ids
    assert second_run.id not in run_ids


def test_invalid_status_filter(
    analysis_repository,
    sample_project,
):

    with pytest.raises(ValueError):

        analysis_repository.get_by_status(
            sample_project.id,
            "invalid_status",
        )


def test_get_pending_runs(
    analysis_repository,
    sample_run,
):

    runs = analysis_repository.get_pending_runs(
        limit=100
    )

    assert sample_run.id in {
        run.id for run in runs
    }

    assert all(
        run.status == "pending"
        for run in runs
    )


def test_get_running_runs(
    analysis_repository,
    running_run,
):

    runs = analysis_repository.get_running_runs(
        limit=100
    )

    assert running_run.id in {
        run.id for run in runs
    }

    assert all(
        run.status == "running"
        for run in runs
    )


# --------------------------------------------------
# Starting an analysis
# --------------------------------------------------


def test_start_analysis_run(running_run):

    assert running_run.status == "running"
    assert running_run.total_requirements == 10
    assert running_run.processed_requirements == 0
    assert running_run.started_at is not None
    assert running_run.completed_at is None


@pytest.mark.parametrize(
    "total_requirements",
    [0, -1],
)
def test_invalid_total_requirements(
    analysis_repository,
    sample_run,
    total_requirements,
):

    with pytest.raises(ValueError):

        analysis_repository.start_run(
            sample_run.id,
            total_requirements=total_requirements,
        )


def test_cannot_start_running_run(
    analysis_repository,
    running_run,
):

    with pytest.raises(ValueError):

        analysis_repository.start_run(
            running_run.id,
            total_requirements=10,
        )


def test_start_nonexistent_run(
    analysis_repository,
):

    assert analysis_repository.start_run(
        uuid4(),
        total_requirements=10,
    ) is None


# --------------------------------------------------
# Progress tracking
# --------------------------------------------------


def test_update_analysis_progress(
    analysis_repository,
    running_run,
):

    run = analysis_repository.update_progress(
        running_run.id,
        processed_requirements=5,
    )

    assert run.processed_requirements == 5
    assert run.total_requirements == 10
    assert run.status == "running"


def test_increment_analysis_progress(
    analysis_repository,
    running_run,
):

    analysis_repository.update_progress(
        running_run.id,
        processed_requirements=3,
    )

    run = analysis_repository.update_progress(
        running_run.id,
        processed_requirements=7,
    )

    assert run.processed_requirements == 7


def test_progress_cannot_decrease(
    analysis_repository,
    running_run,
):

    analysis_repository.update_progress(
        running_run.id,
        processed_requirements=5,
    )

    with pytest.raises(ValueError):

        analysis_repository.update_progress(
            running_run.id,
            processed_requirements=3,
        )

    assert running_run.processed_requirements == 5


@pytest.mark.parametrize(
    "processed_requirements",
    [-1, 11],
)
def test_invalid_progress_values(
    analysis_repository,
    running_run,
    processed_requirements,
):

    with pytest.raises(ValueError):

        analysis_repository.update_progress(
            running_run.id,
            processed_requirements=processed_requirements,
        )


def test_cannot_update_pending_run_progress(
    analysis_repository,
    sample_run,
):

    with pytest.raises(ValueError):

        analysis_repository.update_progress(
            sample_run.id,
            processed_requirements=1,
        )


# --------------------------------------------------
# Successful completion
# --------------------------------------------------


def test_complete_analysis_run(
    analysis_repository,
    running_run,
):

    analysis_repository.update_progress(
        running_run.id,
        processed_requirements=10,
    )

    run = analysis_repository.complete_run(
        running_run.id
    )

    assert run.status == "completed"
    assert run.completed_at is not None
    assert run.completed_at >= run.started_at

    assert (
        run.processed_requirements
        == run.total_requirements
    )


def test_cannot_complete_unfinished_run(
    analysis_repository,
    running_run,
):

    analysis_repository.update_progress(
        running_run.id,
        processed_requirements=5,
    )

    with pytest.raises(ValueError):

        analysis_repository.complete_run(
            running_run.id
        )


def test_cannot_complete_pending_run(
    analysis_repository,
    sample_run,
):

    with pytest.raises(ValueError):

        analysis_repository.complete_run(
            sample_run.id
        )


def test_cannot_restart_completed_run(
    analysis_repository,
    running_run,
):

    analysis_repository.update_progress(
        running_run.id,
        processed_requirements=10,
    )

    analysis_repository.complete_run(
        running_run.id
    )

    with pytest.raises(ValueError):

        analysis_repository.start_run(
            running_run.id,
            total_requirements=10,
        )


# --------------------------------------------------
# Failure handling
# --------------------------------------------------


def test_fail_analysis_run(
    analysis_repository,
    running_run,
):

    analysis_repository.update_progress(
        running_run.id,
        processed_requirements=4,
    )

    run = analysis_repository.fail_run(
        running_run.id,
        error_message="AI provider request timed out",
    )

    assert run.status == "failed"

    assert run.error_message == (
        "AI provider request timed out"
    )

    assert run.completed_at is not None
    assert run.processed_requirements == 4


@pytest.mark.parametrize(
    "error_message",
    ["", "   "],
)
def test_failure_requires_error_message(
    analysis_repository,
    running_run,
    error_message,
):

    with pytest.raises(ValueError):

        analysis_repository.fail_run(
            running_run.id,
            error_message=error_message,
        )


def test_cannot_fail_pending_run(
    analysis_repository,
    sample_run,
):

    with pytest.raises(ValueError):

        analysis_repository.fail_run(
            sample_run.id,
            error_message="Unexpected error",
        )


def test_cannot_restart_failed_run(
    analysis_repository,
    running_run,
):

    analysis_repository.fail_run(
        running_run.id,
        error_message="Processing failed",
    )

    with pytest.raises(ValueError):

        analysis_repository.start_run(
            running_run.id,
            total_requirements=10,
        )


# --------------------------------------------------
# Cancellation
# --------------------------------------------------


def test_cancel_pending_run(
    analysis_repository,
    sample_run,
):

    run = analysis_repository.cancel_run(
        sample_run.id
    )

    assert run.status == "cancelled"
    assert run.started_at is None
    assert run.completed_at is None


def test_cancel_running_run(
    analysis_repository,
    running_run,
):

    analysis_repository.update_progress(
        running_run.id,
        processed_requirements=3,
    )

    run = analysis_repository.cancel_run(
        running_run.id
    )

    assert run.status == "cancelled"
    assert run.completed_at is not None
    assert run.processed_requirements == 3


def test_cannot_restart_cancelled_run(
    analysis_repository,
    sample_run,
):

    analysis_repository.cancel_run(
        sample_run.id
    )

    with pytest.raises(ValueError):

        analysis_repository.start_run(
            sample_run.id,
            total_requirements=10,
        )


def test_cannot_cancel_completed_run(
    analysis_repository,
    running_run,
):

    analysis_repository.update_progress(
        running_run.id,
        processed_requirements=10,
    )

    analysis_repository.complete_run(
        running_run.id
    )

    with pytest.raises(ValueError):

        analysis_repository.cancel_run(
            running_run.id
        )


# --------------------------------------------------
# Counting and dashboard statistics
# --------------------------------------------------


def test_count_runs_by_project(
    analysis_repository,
    sample_run,
):

    analysis_repository.add(
        create_analysis_run(
            sample_run.project_id,
            sample_run.product_id,
        )
    )

    assert analysis_repository.count_by_project(
        sample_run.project_id
    ) == 2


def test_analysis_status_summary(
    analysis_repository,
    sample_run,
):

    second_run = analysis_repository.add(
        create_analysis_run(
            sample_run.project_id,
            sample_run.product_id,
        )
    )

    analysis_repository.start_run(
        second_run.id,
        total_requirements=10,
    )

    summary = analysis_repository.get_status_summary(
        sample_run.project_id
    )

    assert summary == {
        "pending": 1,
        "running": 1,
        "completed": 0,
        "failed": 0,
        "cancelled": 0,
    }


# --------------------------------------------------
# Project isolation
# --------------------------------------------------


def test_analysis_project_isolation(
    project_repository,
    analysis_repository,
    sample_run,
):

    second_project = project_repository.add(
        Project(
            name="Independent Customer Project",
            customer_name="Independent Customer",
        )
    )

    second_run = analysis_repository.add(
        create_analysis_run(
            second_project.id,
            sample_run.product_id,
        )
    )

    runs = analysis_repository.get_by_project(
        sample_run.project_id
    )

    run_ids = {run.id for run in runs}

    assert sample_run.id in run_ids
    assert second_run.id not in run_ids


# --------------------------------------------------
# Pagination
# --------------------------------------------------


def test_analysis_run_pagination(
    analysis_repository,
    sample_project,
    sample_product,
):

    for _ in range(3):

        analysis_repository.add(
            create_analysis_run(
                sample_project.id,
                sample_product.id,
            )
        )

    first_page = analysis_repository.get_by_project(
        sample_project.id,
        offset=0,
        limit=2,
    )

    second_page = analysis_repository.get_by_project(
        sample_project.id,
        offset=2,
        limit=2,
    )

    assert len(first_page) == 2
    assert len(second_page) == 1

    assert {
        run.id for run in first_page
    }.isdisjoint({
        run.id for run in second_page
    })


def test_invalid_pagination(
    analysis_repository,
    sample_project,
):

    with pytest.raises(ValueError):

        analysis_repository.get_by_project(
            sample_project.id,
            offset=-1,
            limit=10,
        )
