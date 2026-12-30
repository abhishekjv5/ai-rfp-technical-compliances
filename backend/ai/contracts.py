"""Provider-independent wire contracts. Validate every result against its request."""

from decimal import Decimal
from typing import Annotated, Generic, Literal, Self, TypeVar
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.core.exceptions import AIResponseError, FileValidationError
from backend.services.image_validation import validate_jpeg, validate_png

EMBEDDING_DIMENSIONS = 1536
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Text = Annotated[str, StringConstraints(pattern=r"\S", max_length=16000)]
Count = Annotated[int, Field(ge=0)]


class Contract(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", strict=True, allow_inf_nan=False,
        hide_input_in_errors=True, ser_json_bytes="base64", val_json_bytes="base64",
    )


class Usage(Contract):
    input_tokens: Count | None = None
    output_tokens: Count | None = None
    cost_usd: Decimal | None = Field(default=None, ge=0)


class Metadata(Contract):
    request_id: UUID
    provider: Identifier = Field(max_length=100)
    requested_model: Identifier
    resolved_model: Identifier | None = None
    elapsed_ms: Count
    attempts: int = Field(ge=1)
    simulated: bool
    usage: Usage | None = None


class Request(Contract):
    request_id: UUID = Field(default_factory=uuid4)


class Result(Contract):
    metadata: Metadata

    def _check_id(self, request: Request) -> None:
        if self.metadata.request_id != request.request_id:
            raise AIResponseError("Response does not match the request.")

    def require_live(self) -> None:
        if self.metadata.simulated:
            raise AIResponseError("Simulated results cannot be published.")


class Task(Request):
    task: Identifier
    task_version: Identifier
    schema_version: Identifier
    instructions: Text = Field(repr=False)


class Source(Contract):
    source_id: Identifier
    text: Text = Field(repr=False)


class GenerationRequest(Task):
    sources: tuple[Source, ...] = Field(min_length=1, max_length=32, repr=False)

    @model_validator(mode="after")
    def distinct_sources(self) -> Self:
        if len({s.source_id for s in self.sources}) != len(self.sources):
            raise ValueError("Duplicate source ID.")
        return self


class Evidence(Contract):
    source_id: Identifier
    quote: Text = Field(repr=False)


class GroundedOutput(Contract):
    """Subclass for each task's domain fields."""

    evidence: tuple[Evidence, ...] = Field(min_length=1, max_length=128)


Output = TypeVar("Output", bound=GroundedOutput)


class GenerationResult(Result, Generic[Output]):
    output: Output = Field(repr=False)

    def validate_for(self, request: GenerationRequest) -> Self:
        self._check_id(request)
        sources = {s.source_id: s.text for s in request.sources}
        for citation in self.output.evidence:
            if citation.quote not in sources.get(citation.source_id, ""):
                raise AIResponseError("Evidence does not match the supplied sources.")
        return self


class Region(Contract):
    """Normalized coordinates in the original page, measured from top left."""

    left: float = Field(ge=0, le=1)
    top: float = Field(ge=0, le=1)
    right: float = Field(ge=0, le=1)
    bottom: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def positive_area(self) -> Self:
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("Region must have positive area.")
        return self

    def contains(self, other: Self) -> bool:
        return (self.left <= other.left and self.top <= other.top
                and self.right >= other.right and self.bottom >= other.bottom)


class VisionRequest(Task):
    source_id: Identifier
    location: Literal["page", "slide"]
    number: int = Field(ge=1)
    crop: Region | None = None
    media_type: Literal["image/png", "image/jpeg"]
    image: bytes = Field(min_length=1, max_length=8 * 1024 * 1024, repr=False)

    @model_validator(mode="after")
    def verify_image(self) -> Self:
        check = validate_png if self.media_type == "image/png" else validate_jpeg
        try:
            check(self.image)
        except FileValidationError:
            raise ValueError("Image does not match the expected format.") from None
        return self


class Observation(Contract):
    text: Text = Field(repr=False)
    region: Region
    confidence: float | None = Field(default=None, ge=0, le=1)


class VisionResult(Result):
    source_id: Identifier
    location: Literal["page", "slide"]
    number: int = Field(ge=1)
    observations: tuple[Observation, ...] = Field(max_length=256)

    def validate_for(self, request: VisionRequest) -> Self:
        self._check_id(request)
        if (self.source_id, self.location, self.number) != (
            request.source_id, request.location, request.number
        ):
            raise AIResponseError("Unexpected image location.")
        if request.crop and any(not request.crop.contains(o.region) for o in self.observations):
            raise AIResponseError("Observation lies outside the requested crop.")
        return self


class EmbeddingRequest(Request):
    profile: Identifier
    purpose: Literal["document", "query"]
    dimensions: Literal[1536] = EMBEDDING_DIMENSIONS
    items: tuple[Source, ...] = Field(min_length=1, max_length=64, repr=False)

    @model_validator(mode="after")
    def distinct_items(self) -> Self:
        if len({i.source_id for i in self.items}) != len(self.items):
            raise ValueError("Duplicate embedding input ID.")
        return self


class Embedding(Contract):
    source_id: Identifier
    vector: tuple[float, ...] = Field(
        min_length=EMBEDDING_DIMENSIONS, max_length=EMBEDDING_DIMENSIONS, repr=False,
    )

    @model_validator(mode="after")
    def nonzero(self) -> Self:
        if not any(self.vector):
            raise ValueError("Zero vectors are unsupported.")
        return self


class EmbeddingResult(Result):
    profile: Identifier
    items: tuple[Embedding, ...] = Field(min_length=1, max_length=64)

    def validate_for(self, request: EmbeddingRequest) -> Self:
        self._check_id(request)
        if self.profile != request.profile or tuple(i.source_id for i in self.items) != tuple(
            i.source_id for i in request.items
        ):
            raise AIResponseError("Embedding profile or ordered batch mismatch.")
        return self
