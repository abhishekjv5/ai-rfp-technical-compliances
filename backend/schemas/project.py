
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


ProjectStatus = Literal[
    "draft",
    "in_progress",
    "completed",
    "archived",
]


# ==================================================
# Base request schema
# ==================================================


class ProjectRequestBase(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


# ==================================================
# Project creation schema
# ==================================================


class ProjectCreate(ProjectRequestBase):

    name: str = Field(
        min_length=1,
        max_length=255,
    )

    customer_name: str = Field(
        min_length=1,
        max_length=255,
    )

    rfp_reference: str | None = Field(
        default=None,
        max_length=100,
    )

    description: str | None = Field(
        default=None,
        max_length=10000,
    )

    @field_validator(
        "rfp_reference",
        "description",
        mode="before",
    )
    @classmethod
    def normalize_optional_fields(cls, value):

        if isinstance(value, str):

            return value.strip() or None

        return value


# ==================================================
# Project update schema
# ==================================================


class ProjectUpdate(ProjectRequestBase):

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    customer_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    rfp_reference: str | None = Field(
        default=None,
        max_length=100,
    )

    description: str | None = Field(
        default=None,
        max_length=10000,
    )

    @field_validator(
        "rfp_reference",
        "description",
        mode="before",
    )
    @classmethod
    def normalize_optional_fields(cls, value):

        if isinstance(value, str):

            return value.strip() or None

        return value

    @model_validator(mode="after")
    def validate_update(self):

        if not self.model_fields_set:

            raise ValueError(
                "At least one project field must be provided."
            )

        for field_name in (
            "name",
            "customer_name",
        ):

            if (
                field_name in self.model_fields_set
                and getattr(self, field_name) is None
            ):

                raise ValueError(
                    f"{field_name} cannot be null."
                )

        return self


# ==================================================
# Project status update schema
# ==================================================


class ProjectStatusUpdate(ProjectRequestBase):

    status: ProjectStatus


# ==================================================
# Project response schema
# ==================================================


class ProjectResponse(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
        frozen=True,
    )

    id: UUID

    name: str

    customer_name: str

    rfp_reference: str | None

    description: str | None

    status: ProjectStatus

    created_at: datetime

    updated_at: datetime | None


# ==================================================
# Paginated project response
# ==================================================


class ProjectListResponse(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    items: list[ProjectResponse]

    total: int = Field(ge=0)

    offset: int = Field(ge=0)

    limit: int = Field(
        ge=1,
        le=1000,
    )

    @property
    def has_more(self) -> bool:

        return (
            self.offset + len(self.items)
            < self.total
        )


# ==================================================
# Project status summary
# ==================================================


class ProjectStatusSummary(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    draft: int = Field(
        default=0,
        ge=0,
    )

    in_progress: int = Field(
        default=0,
        ge=0,
    )

    completed: int = Field(
        default=0,
        ge=0,
    )

    archived: int = Field(
        default=0,
        ge=0,
    )

    @property
    def total(self) -> int:

        return (
            self.draft
            + self.in_progress
            + self.completed
            + self.archived
        )
