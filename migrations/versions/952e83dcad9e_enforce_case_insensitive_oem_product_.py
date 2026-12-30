"""enforce case insensitive oem product uniqueness

Revision ID: 952e83dcad9e
Revises: 9daa6045c084
Create Date: 2026-12-17 15:58:35.234215

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '952e83dcad9e'
down_revision: Union[str, Sequence[str], None] = '9daa6045c084'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    op.create_index(
        "uq_oem_products_manufacturer_model_ci",
        "oem_products",
        [
            sa.text("lower(manufacturer)"),
            sa.text("lower(model_name)"),
        ],
        unique=True,
    )

    op.drop_constraint(
        "uq_oem_products_manufacturer_model",
        "oem_products",
        type_="unique",
    )


def downgrade() -> None:
    """Downgrade schema."""

    op.create_unique_constraint(
        "uq_oem_products_manufacturer_model",
        "oem_products",
        ["manufacturer", "model_name"],
    )

    op.drop_index(
        "uq_oem_products_manufacturer_model_ci",
        table_name="oem_products",
    )