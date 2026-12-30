
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.core.config import settings

from backend.core.exceptions import (
    InvalidStateError,
    ResourceNotFoundError,
)

from backend.core.logging_config import (
    configure_logging,
    shutdown_logging,
)

from backend.schemas.project import (
    ProjectCreate,
    ProjectUpdate,
    ProjectStatusUpdate,
)

from backend.services.project_service import (
    ProjectService,
)


TEST_DATABASE_NAME = "rfpdb_test"


def main():

    configure_logging()

    engine = None

    try:

        test_url = settings.database_url.set(
            database=TEST_DATABASE_NAME
        )

        engine = create_engine(
            test_url,
            pool_pre_ping=True,
        )

        with engine.connect() as connection:

            transaction = connection.begin()

            try:

                database_name = connection.execute(
                    text("SELECT current_database()")
                ).scalar_one()

                if database_name != TEST_DATABASE_NAME:

                    raise RuntimeError(
                        f"Unsafe verification database: "
                        f"{database_name}"
                    )

                print(
                    "\nConnected database:",
                    database_name,
                )

                initial_count = connection.execute(
                    text("SELECT COUNT(*) FROM projects")
                ).scalar_one()

                test_session_factory = sessionmaker(
                    bind=connection,
                    autoflush=False,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                )

                service = ProjectService(
                    session_factory=test_session_factory,
                )

                unique_reference = (
                    f"VERIFY-{uuid4().hex}"
                )

                customer_name = (
                    f"Verification Customer {uuid4().hex}"
                )

                # --------------------------------------
                # Create project
                # --------------------------------------

                print("\n1. Creating project")

                project = service.create_project(
                    ProjectCreate(
                        name="Enterprise Storage Modernization",
                        customer_name=customer_name,
                        rfp_reference=unique_reference,
                        description="Initial technical scope.",
                    )
                )

                project_id = project.id

                print("Project ID:", project_id)
                print("Project status:", project.status)

                assert project.status == "draft"

                # --------------------------------------
                # Retrieve project
                # --------------------------------------

                print("\n2. Retrieving project")

                retrieved = service.get_project(
                    project_id
                )

                assert retrieved.id == project_id

                assert retrieved.name == project.name

                print("Project retrieved successfully.")

                # --------------------------------------
                # Update project
                # --------------------------------------

                print("\n3. Updating project")

                updated = service.update_project(
                    project_id,
                    ProjectUpdate(
                        description=(
                            "Updated enterprise storage scope."
                        )
                    ),
                )

                assert updated.description == (
                    "Updated enterprise storage scope."
                )

                assert updated.name == project.name

                print("Description:", updated.description)

                # --------------------------------------
                # Search project
                # --------------------------------------

                print("\n4. Searching project")

                results = service.search_projects(
                    unique_reference,
                    limit=10,
                )

                assert results.total == 1

                assert results.items[0].id == project_id

                print("Matching projects:", results.total)

                # --------------------------------------
                # Filter by customer
                # --------------------------------------

                print("\n5. Filtering by customer")

                results = service.get_projects_by_customer(
                    customer_name
                )

                assert results.total == 1

                assert results.items[0].id == project_id

                print("Matching projects:", results.total)

                # --------------------------------------
                # Filter by RFP reference
                # --------------------------------------

                print("\n6. Filtering by RFP reference")

                results = (
                    service.get_projects_by_rfp_reference(
                        unique_reference
                    )
                )

                assert results.total == 1

                assert results.items[0].id == project_id

                print("Matching projects:", results.total)

                # --------------------------------------
                # Start project
                # --------------------------------------

                print("\n7. Starting project")

                project = service.change_status(
                    project_id,
                    ProjectStatusUpdate(
                        status="in_progress",
                    ),
                )

                assert project.status == "in_progress"

                print("Status:", project.status)

                # --------------------------------------
                # Complete project
                # --------------------------------------

                print("\n8. Completing project")

                project = service.change_status(
                    project_id,
                    ProjectStatusUpdate(
                        status="completed",
                    ),
                )

                assert project.status == "completed"

                print("Status:", project.status)

                # --------------------------------------
                # Archive project
                # --------------------------------------

                print("\n9. Archiving project")

                project = service.archive_project(
                    project_id
                )

                assert project.status == "archived"

                print("Status:", project.status)

                # --------------------------------------
                # Reject archived project modification
                # --------------------------------------

                print("\n10. Editing archived project")

                try:

                    service.update_project(
                        project_id,
                        ProjectUpdate(
                            name="Invalid archived update",
                        ),
                    )

                except InvalidStateError:

                    print(
                        "Archived project update rejected."
                    )

                else:

                    raise AssertionError(
                        "Archived project update was accepted."
                    )

                # --------------------------------------
                # Restore project
                # --------------------------------------

                print("\n11. Restoring project")

                project = service.restore_project(
                    project_id
                )

                assert project.status == "draft"

                print("Status:", project.status)

                # --------------------------------------
                # Reject invalid status transition
                # --------------------------------------

                print("\n12. Invalid status transition")

                try:

                    service.change_status(
                        project_id,
                        ProjectStatusUpdate(
                            status="completed",
                        ),
                    )

                except InvalidStateError:

                    print(
                        "Invalid status transition rejected."
                    )

                else:

                    raise AssertionError(
                        "Invalid transition was accepted."
                    )

                # --------------------------------------
                # Dashboard summary
                # --------------------------------------

                print("\n13. Project dashboard summary")

                summary = service.get_status_summary()

                print(summary.model_dump())

                print("Total projects:", summary.total)

                assert summary.total == initial_count + 1

                # --------------------------------------
                # Pagination
                # --------------------------------------

                print("\n14. Project pagination")

                results = service.list_projects(
                    offset=0,
                    limit=10,
                )

                assert results.total == initial_count + 1

                assert len(results.items) <= 10

                print("Total projects:", results.total)

                print("Returned projects:", len(results.items))

                print("Has more:", results.has_more)

                # --------------------------------------
                # Nonexistent project
                # --------------------------------------

                print("\n15. Retrieving nonexistent project")

                try:

                    service.get_project(uuid4())

                except ResourceNotFoundError:

                    print(
                        "Missing project correctly rejected."
                    )

                else:

                    raise AssertionError(
                        "Missing project was not rejected."
                    )

                print(
                    "\nAll project service operations verified."
                )

            finally:

                if transaction.is_active:

                    transaction.rollback()

                print(
                    "\nVerification transaction rolled back."
                )

            remaining = connection.execute(
                text("SELECT COUNT(*) FROM projects")
            ).scalar_one()

            print(
                "Initial project count:",
                initial_count,
            )

            print(
                "Final project count:",
                remaining,
            )

            assert remaining == initial_count

            print(
                "\nProject service verification "
                "completed successfully."
            )

    finally:

        if engine is not None:

            engine.dispose()

        shutdown_logging()


if __name__ == "__main__":

    main()
