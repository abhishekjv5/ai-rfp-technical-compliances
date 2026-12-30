
from datetime import datetime
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    TypeAdapter,
    field_validator,
    model_validator,
)


# ==================================================
# HTTP and HTTPS URL validator
# ==================================================


HTTP_URL_ADAPTER = TypeAdapter(HttpUrl)


# ==================================================
# Common request schema
# ==================================================


class OEMProductRequestBase(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        frozen=True,
    )

    @field_validator(
        "product_family",
        "description",
        "official_url",
        mode="before",
        check_fields=False,
    )
    @classmethod
    def normalize_optional_text(cls, value):

        if isinstance(value, str):

            value = value.strip()

            if not value:

                return None

        return value

    @field_validator(
        "official_url",
        check_fields=False,
    )
    @classmethod
    def validate_official_url(cls, value):

        if value is None:

            return None

        parsed_url = HTTP_URL_ADAPTER.validate_python(
            value
        )

        if (
            parsed_url.username is not None
            or parsed_url.password is not None
        ):

            raise ValueError(
                "Official URL must not contain "
                "embedded credentials."
            )

        return value


# ==================================================
# Create OEM product
# ==================================================


class OEMProductCreate(OEMProductRequestBase):

    manufacturer: str = Field(
        min_length=1,
        max_length=255,
    )

    model_name: str = Field(
        min_length=1,
        max_length=255,
    )

    product_family: str | None = Field(
        default=None,
        max_length=255,
    )

    category: str = Field(
        min_length=1,
        max_length=100,
    )

    description: str | None = Field(
        default=None,
        max_length=10000,
    )

    official_url: str | None = Field(
        default=None,
        max_length=2048,
    )


# ==================================================
# Update OEM product
# ==================================================


class OEMProductUpdate(OEMProductRequestBase):

    manufacturer: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    model_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    product_family: str | None = Field(
        default=None,
        max_length=255,
    )

    category: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )

    description: str | None = Field(
        default=None,
        max_length=10000,
    )

    official_url: str | None = Field(
        default=None,
        max_length=2048,
    )

    @model_validator(mode="after")
    def validate_update_request(self):

        if not self.model_fields_set:

            raise ValueError(
                "At least one product field "
                "must be provided."
            )

        required_fields = {
            "manufacturer",
            "model_name",
            "category",
        }

        for field_name in required_fields:

            if (
                field_name in self.model_fields_set
                and getattr(self, field_name) is None
            ):

                raise ValueError(
                    f"{field_name} cannot be null."
                )

        return self


# ==================================================
# Product activation status request
# ==================================================


class OEMProductActiveStatus(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
    )

    is_active: bool


# ==================================================
# OEM product response
# ==================================================


class OEMProductResponse(BaseModel):

    model_config = ConfigDict(
        from_attributes=True,
        frozen=True,
    )

    id: UUID

    manufacturer: str

    model_name: str

    product_family: str | None

    category: str

    description: str | None

    official_url: str | None

    is_active: bool

    created_at: datetime

    updated_at: datetime

    @property
    def display_name(self) -> str:

        return (
            f"{self.manufacturer} "
            f"{self.model_name}"
        )


# ==================================================
# Paginated OEM product response
# ==================================================


class OEMProductListResponse(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    items: list[OEMProductResponse]

    total: int = Field(
        ge=0,
    )

    offset: int = Field(
        ge=0,
    )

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
# OEM product catalogue summary
# ==================================================


class OEMProductSummary(BaseModel):

    model_config = ConfigDict(
        frozen=True,
    )

    active: int = Field(
        default=0,
        ge=0,
    )

    inactive: int = Field(
        default=0,
        ge=0,
    )

    manufacturers: int = Field(
        default=0,
        ge=0,
    )

    categories: int = Field(
        default=0,
        ge=0,
    )

    @property
    def total(self) -> int:

        return self.active + self.inactive

    @property
    def active_percentage(self) -> float:

        if self.total == 0:

            return 0.0

        return (
            self.active / self.total
        ) * 100
