
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest

from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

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
# Helper functions
# --------------------------------------------------


def create_project(project_id=None):

    return Project(
        id=project_id or uuid4(),
        name="Transaction Test Project",
        customer_name="Transaction Test Customer",
        rfp_reference=f"TX-{uuid4().hex[:12]}",
    )


def create_session(test_engine):

    return Session(
        bind=test_engine,
        autoflush=False,
        expire_on_commit=False,
    )


# --------------------------------------------------
# Safe cleanup for committed test records
# --------------------------------------------------


@pytest.fixture
def committed_records(test_engine):

    records = {
        "projects": [],
        "products": [],
        "runs": [],
    }

    yield records

    # Delete child records before parent records.

    with test_engine.begin() as connection:

        if records["runs"]:

            connection.execute(
                delete(AnalysisRun).where(
                    AnalysisRun.id.in_(
                        records["runs"]
                    )
                )
            )

        if records["products"]:

            connection.execute(
                delete(OEMProduct).where(
                    OEMProduct.id.in_(
                        records["products"]
                    )
                )
            )

        if records["projects"]:

            connection.execute(
                delete(Project).where(
                    Project.id.in_(
                        records["projects"]
                    )
                )
            )


@pytest.fixture
def committed_analysis_run(
    test_engine,
    committed_records,
):

    project_id = uuid4()
    product_id = uuid4()
    run_id = uuid4()

    committed_records["projects"].append(
        project_id
    )

    committed_records["products"].append(
        product_id
    )

    committed_records["runs"].append(
        run_id
    )

    with create_session(test_engine) as session:

        project_repo = ProjectRepository(session)

        product_repo = OEMProductRepository(session)

        analysis_repo = AnalysisRunRepository(session)

        project_repo.add(
            create_project(project_id)
        )

        product_repo.add(
            OEMProduct(
                id=product_id,
                manufacturer="Concurrency Test OEM",
                model_name=f"Model-{uuid4().hex[:12]}",
                category="Storage",
            )
        )

        analysis_repo.add(
            AnalysisRun(
                id=run_id,
                project_id=project_id,
                product_id=product_id,
                run_name="Concurrency Test Analysis",
            )
        )

        session.commit()

    return run_id


# --------------------------------------------------
# TEST 1: Repository flush is not a commit
# --------------------------------------------------


def test_repository_flush_does_not_commit(
    test_engine,
    committed_records,
):

    project_id = uuid4()

    committed_records["projects"].append(
        project_id
    )

    with create_session(test_engine) as writer:

        repository = ProjectRepository(writer)

        repository.add(
            create_project(project_id)
        )

        assert repository.get_by_id(
            project_id
        ) is not None

        # An independent session must not see
        # the uncommitted project.

        with create_session(test_engine) as reader:

            reader_repository = ProjectRepository(
                reader
            )

            assert reader_repository.get_by_id(
                project_id
            ) is None

        writer.rollback()


# --------------------------------------------------
# TEST 2: Commit makes records visible
# --------------------------------------------------


def test_commit_makes_record_visible(
    test_engine,
    committed_records,
):

    project_id = uuid4()

    committed_records["projects"].append(
        project_id
    )

    with create_session(test_engine) as writer:

        repository = ProjectRepository(writer)

        repository.add(
            create_project(project_id)
        )

        writer.commit()

    # Read using an entirely independent session.

    with create_session(test_engine) as reader:

        repository = ProjectRepository(reader)

        project = repository.get_by_id(
            project_id
        )

        assert project is not None
        assert project.id == project_id


# --------------------------------------------------
# TEST 3: Rollback removes uncommitted records
# --------------------------------------------------


def test_rollback_removes_uncommitted_record(
    test_engine,
    committed_records,
):

    project_id = uuid4()

    committed_records["projects"].append(
        project_id
    )

    with create_session(test_engine) as session:

        repository = ProjectRepository(session)

        repository.add(
            create_project(project_id)
        )

        session.rollback()

    with create_session(test_engine) as reader:

        repository = ProjectRepository(reader)

        assert repository.get_by_id(
            project_id
        ) is None


# --------------------------------------------------
# TEST 4: Multiple repositories share a transaction
# --------------------------------------------------


def test_multiple_repositories_rollback_together(
    test_engine,
    committed_records,
):

    project_id = uuid4()
    product_id = uuid4()
    run_id = uuid4()

    committed_records["projects"].append(
        project_id
    )

    committed_records["products"].append(
        product_id
    )

    committed_records["runs"].append(
        run_id
    )

    with create_session(test_engine) as session:

        project_repo = ProjectRepository(session)

        product_repo = OEMProductRepository(session)

        analysis_repo = AnalysisRunRepository(session)

        project_repo.add(
            create_project(project_id)
        )

        product_repo.add(
            OEMProduct(
                id=product_id,
                manufacturer="Transaction Test OEM",
                model_name=f"Model-{uuid4().hex[:12]}",
                category="Storage",
            )
        )

        analysis_repo.add(
            AnalysisRun(
                id=run_id,
                project_id=project_id,
                product_id=product_id,
                run_name="Rollback Test Analysis",
            )
        )

        session.rollback()

    with create_session(test_engine) as reader:

        assert reader.get(
            Project,
            project_id,
        ) is None

        assert reader.get(
            OEMProduct,
            product_id,
        ) is None

        assert reader.get(
            AnalysisRun,
            run_id,
        ) is None


# --------------------------------------------------
# TEST 5: Constraint failure rolls back transaction
# --------------------------------------------------


def test_constraint_failure_rolls_back_transaction(
    test_engine,
    committed_records,
):

    valid_id = uuid4()
    invalid_id = uuid4()

    committed_records["projects"].extend([
        valid_id,
        invalid_id,
    ])

    with create_session(test_engine) as session:

        repository = ProjectRepository(session)

        with pytest.raises(IntegrityError):

            with session.begin():

                repository.add(
                    create_project(valid_id)
                )

                invalid_project = create_project(
                    invalid_id
                )

                invalid_project.status = (
                    "invalid_status"
                )

                repository.add(invalid_project)

    with create_session(test_engine) as reader:

        assert reader.get(
            Project,
            valid_id,
        ) is None

        assert reader.get(
            Project,
            invalid_id,
        ) is None


# --------------------------------------------------
# TEST 6: Savepoint isolates a failed operation
# --------------------------------------------------


def test_savepoint_preserves_valid_operations(
    test_engine,
    committed_records,
):

    valid_id = uuid4()
    invalid_id = uuid4()

    committed_records["projects"].extend([
        valid_id,
        invalid_id,
    ])

    with create_session(test_engine) as session:

        repository = ProjectRepository(session)

        with session.begin():

            repository.add(
                create_project(valid_id)
            )

            with pytest.raises(IntegrityError):

                with session.begin_nested():

                    invalid_project = create_project(
                        invalid_id
                    )

                    invalid_project.status = (
                        "invalid_status"
                    )

                    repository.add(invalid_project)

        # Outer transaction has committed.

    with create_session(test_engine) as reader:

        assert reader.get(
            Project,
            valid_id,
        ) is not None

        assert reader.get(
            Project,
            invalid_id,
        ) is None


# --------------------------------------------------
# TEST 7: Analysis run row-level locking
# --------------------------------------------------


@pytest.mark.concurrency
def test_analysis_run_row_lock(
    test_engine,
    committed_analysis_run,
):

    run_id = committed_analysis_run

    with create_session(test_engine) as worker_a:

        repository_a = AnalysisRunRepository(
            worker_a
        )

        repository_a.start_run(
            run_id,
            total_requirements=10,
        )

        # Worker A has not committed.
        # Its transaction should hold the row lock.

        with create_session(test_engine) as worker_b:

            worker_b.execute(
                text(
                    "SET LOCAL lock_timeout = '500ms'"
                )
            )

            repository_b = AnalysisRunRepository(
                worker_b
            )

            with pytest.raises(
                OperationalError
            ) as error:

                repository_b.start_run(
                    run_id,
                    total_requirements=10,
                )

            # PostgreSQL lock_not_available SQLSTATE.

            assert (
                error.value.orig.sqlstate
                == "55P03"
            )

            worker_b.rollback()

        worker_a.commit()

    with create_session(test_engine) as reader:

        run = reader.get(
            AnalysisRun,
            run_id,
        )

        assert run.status == "running"


# --------------------------------------------------
# TEST 8: Two workers cannot start the same run
# --------------------------------------------------


@pytest.mark.concurrency
def test_concurrent_analysis_start(
    test_engine,
    committed_analysis_run,
):

    run_id = committed_analysis_run

    first_worker_ready = Event()
    second_worker_attempting = Event()

    def worker_a():

        with create_session(test_engine) as session:

            session.execute(
                text(
                    "SET LOCAL lock_timeout = '5s'"
                )
            )

            repository = AnalysisRunRepository(
                session
            )

            repository.start_run(
                run_id,
                total_requirements=10,
            )

            first_worker_ready.set()

            if not second_worker_attempting.wait(
                timeout=5
            ):

                raise TimeoutError(
                    "Second worker did not start"
                )

            session.commit()

            return "started"

    def worker_b():

        if not first_worker_ready.wait(
            timeout=5
        ):

            raise TimeoutError(
                "First worker did not start"
            )

        with create_session(test_engine) as session:

            session.execute(
                text(
                    "SET LOCAL lock_timeout = '5s'"
                )
            )

            repository = AnalysisRunRepository(
                session
            )

            second_worker_attempting.set()

            try:

                repository.start_run(
                    run_id,
                    total_requirements=10,
                )

                session.commit()

                return "started"

            except ValueError:

                session.rollback()

                return "rejected"

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        first = executor.submit(worker_a)

        second = executor.submit(worker_b)

        first_result = first.result(timeout=15)

        second_result = second.result(timeout=15)

    assert first_result == "started"
    assert second_result == "rejected"

    with create_session(test_engine) as reader:

        run = reader.get(
            AnalysisRun,
            run_id,
        )

        assert run.status == "running"
        assert run.total_requirements == 10


# --------------------------------------------------
# TEST 9: Stale ORM state is refreshed before locking
# --------------------------------------------------


@pytest.mark.concurrency
def test_stale_analysis_state_is_refreshed(
    test_engine,
    committed_analysis_run,
):

    run_id = committed_analysis_run

    with create_session(test_engine) as worker_b:

        repository_b = AnalysisRunRepository(
            worker_b
        )

        cached_run = repository_b.get_by_id(
            run_id
        )

        assert cached_run.status == "pending"

        with create_session(test_engine) as worker_a:

            repository_a = AnalysisRunRepository(
                worker_a
            )

            repository_a.start_run(
                run_id,
                total_requirements=10,
            )

            worker_a.commit()

        # Worker B still has an old ORM object.

        assert cached_run.status == "pending"

        # The repository must reload the locked row
        # rather than trust the stale ORM state.

        with pytest.raises(ValueError):

            repository_b.start_run(
                run_id,
                total_requirements=10,
            )

        worker_b.rollback()
