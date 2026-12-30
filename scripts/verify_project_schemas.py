
import json

from pydantic import ValidationError

from backend.schemas.project import (
    ProjectCreate,
    ProjectUpdate,
    ProjectStatusUpdate,
    ProjectStatusSummary,
)


def main():

    print("\n1. Project creation schema")

    project = ProjectCreate(
        name="  Enterprise Storage Modernization  ",
        customer_name="  ABC Technologies  ",
        rfp_reference="RFP-2026-001",
        description="Enterprise storage procurement.",
    )

    print(
        json.dumps(
            project.model_dump(),
            indent=4,
        )
    )

    assert project.name == (
        "Enterprise Storage Modernization"
    )

    assert project.customer_name == (
        "ABC Technologies"
    )

    print("\n2. Partial project update")

    update = ProjectUpdate(
        description="Updated technical requirements."
    )

    changes = update.model_dump(
        exclude_unset=True
    )

    print(changes)

    assert changes == {
        "description": "Updated technical requirements."
    }

    print("\n3. Clearing optional fields")

    update = ProjectUpdate(
        rfp_reference="   ",
    )

    changes = update.model_dump(
        exclude_unset=True
    )

    print(changes)

    assert changes == {
        "rfp_reference": None,
    }

    print("\n4. Project status validation")

    status = ProjectStatusUpdate(
        status="in_progress",
    )

    print(status.model_dump())

    print("\n5. Invalid project creation")

    try:

        ProjectCreate(
            name="   ",
            customer_name="ABC Technologies",
        )

    except ValidationError:

        print("Empty project name rejected.")

    else:

        raise AssertionError(
            "Invalid project name was accepted."
        )

    print("\n6. Invalid project update")

    try:

        ProjectUpdate(
            name=None,
        )

    except ValidationError:

        print("Null project name rejected.")

    else:

        raise AssertionError(
            "Null project name was accepted."
        )

    print("\n7. Empty project update")

    try:

        ProjectUpdate()

    except ValidationError:

        print("Empty update rejected.")

    else:

        raise AssertionError(
            "Empty update was accepted."
        )

    print("\n8. Invalid project status")

    try:

        ProjectStatusUpdate(
            status="deleted",
        )

    except ValidationError:

        print("Invalid status rejected.")

    else:

        raise AssertionError(
            "Invalid status was accepted."
        )

    print("\n9. Project status summary")

    summary = ProjectStatusSummary(
        draft=3,
        in_progress=5,
        completed=8,
        archived=2,
    )

    print(summary.model_dump())

    print("Total projects:", summary.total)

    assert summary.total == 18

    print(
        "\nProject schema verification completed successfully."
    )


if __name__ == "__main__":

    main()
