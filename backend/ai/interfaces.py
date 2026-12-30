"""Adapters must validate their typed result against the request before returning."""

from typing import Protocol

from backend.ai.contracts import (
    EmbeddingRequest, EmbeddingResult, GenerationRequest, GenerationResult,
    Output, VisionRequest, VisionResult,
)


class StructuredProvider(Protocol):
    async def generate(
        self, request: GenerationRequest, output_type: type[Output],
    ) -> GenerationResult[Output]: ...


class VisionProvider(Protocol):
    async def observe(self, request: VisionRequest) -> VisionResult: ...


class EmbeddingProvider(Protocol):
    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult: ...
