"""add updated_at to oem documents

Revision ID: d1755d1a75f7
Revises: 952e83dcad9e
Create Date: 2026-12-21 11:34:43.716935

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# Revision identifiers used by Alembic.

revision: str = "d1755d1a75f7"

down_revision: Union[str, Sequence[str], None] = (
    "952e83dcad9e"
)

branch_labels: Union[str, Sequence[str], None] = None

depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add and initialize the OEM document update timestamp."""

    # Step 1: Add the column temporarily as nullable.
    op.add_column(
        "oem_documents",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # Step 2: Initialize existing records using uploaded_at.
    op.execute(
        sa.text(
            """
            UPDATE oem_documents
            SET updated_at = uploaded_at
            WHERE updated_at IS NULL
            """
        )
    )

    # Step 3: Enforce NOT NULL and configure the server default.
    op.alter_column(
        "oem_documents",
        "updated_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    )


def downgrade() -> None:
    """Remove the OEM document update timestamp."""

    op.drop_column(
        "oem_documents",
        "updated_at",
    )