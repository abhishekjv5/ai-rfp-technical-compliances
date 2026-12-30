"""Explicit offline test adapters. No SDK, credentials, storage or network access."""

from hashlib import sha256, shake_256

from backend.ai.contracts import (
    EMBEDDING_DIMENSIONS, Embedding, EmbeddingRequest, EmbeddingResult,
    GenerationRequest, GenerationResult, GroundedOutput, Metadata, Observation,
    Output, Region, Request, VisionRequest, VisionResult,
)
from backend.ai.responses import parse_generation_response
from backend.core.exceptions import AIProviderError

OFFLINE_PROFILE = "offline-fixture-1536-v1"


def _metadata(request: Request, model: str) -> Metadata:
    return Metadata(
        request_id=request.request_id, provider="offline", requested_model=model,
        resolved_model=model, elapsed_ms=0, attempts=1, simulated=True,
    )


def _image_key(request: VisionRequest) -> tuple[str, bytes]:
    # Retries may carry a new request ID. Do not retain the source image.
    context = request.model_dump_json(exclude={"request_id", "image"})
    return context, sha256(request.image).digest()


def _project(region: Region, crop: Region) -> Region:
    """Map normalized image coordinates into the original page or slide."""
    def scale(value: float, start: float, end: float) -> float:
        return end if value == 1 else start + value * (end - start)

    return Region(
        left=scale(region.left, crop.left, crop.right),
        right=scale(region.right, crop.left, crop.right),
        top=scale(region.top, crop.top, crop.bottom),
        bottom=scale(region.bottom, crop.top, crop.bottom),
    )


class FixtureVisionProvider:
    """Replay known observations expressed relative to the supplied image."""

    def __init__(self, request: VisionRequest, observations: tuple[Observation, ...]):
        self._key = _image_key(request)
        self._observations = tuple(observations)

    async def observe(self, request: VisionRequest) -> VisionResult:
        if _image_key(request) != self._key:
            raise AIProviderError("No matching offline vision fixture.")
        observations = self._observations
        if request.crop is not None:
            observations = tuple(
                Observation(text=item.text, confidence=item.confidence,
                            region=_project(item.region, request.crop))
                for item in observations
            )
        return VisionResult(
            metadata=_metadata(request, "fixture-vision-v1"),
            source_id=request.source_id, location=request.location,
            number=request.number, observations=observations,
        ).validate_for(request)


class FixtureEmbeddingProvider:
    """Stable test vectors for batch plumbing. No semantic similarity guarantee."""

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult:
        if request.profile != OFFLINE_PROFILE:
            raise AIProviderError("Unsupported offline embedding profile.")
        items = []
        for source in request.items:
            # Identical text yields the same vector across query and document batches.
            data = shake_256(source.text.encode("utf-8")).digest(EMBEDDING_DIMENSIONS)
            vector = tuple((byte - 127.5) / 127.5 for byte in data)
            items.append(Embedding(source_id=source.source_id, vector=vector))
        return EmbeddingResult(
            metadata=_metadata(request, OFFLINE_PROFILE),
            profile=OFFLINE_PROFILE, items=tuple(items),
        ).validate_for(request)


def _generation_key(request: GenerationRequest) -> bytes:
    payload = request.model_dump_json(exclude={"request_id"})
    return sha256(payload.encode("utf-8")).digest()


class FixtureStructuredProvider:
    """Replay synthetic JSON only for the registered task, sources and output schema."""

    def __init__(
        self, request: GenerationRequest, output_type: type[GroundedOutput], content: str | bytes,
    ):
        self._key = _generation_key(request)
        self._output_type = output_type
        self._content = content

    async def generate(
        self, request: GenerationRequest, output_type: type[Output],
    ) -> GenerationResult[Output]:
        if self._output_type is not output_type or self._key != _generation_key(request):
            raise AIProviderError("No matching offline generation fixture.")
        return parse_generation_response(
            self._content, request=request, output_type=output_type,
            metadata=_metadata(request, "fixture-generation-v1"),
        )
