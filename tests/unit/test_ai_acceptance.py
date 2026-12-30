"""Exercise the AI foundation with synthetic data and no provider credentials."""

import asyncio
import os
import socket
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw

from backend.ai.contracts import (
    EmbeddingRequest, GenerationRequest, GroundedOutput, Observation, Region,
    Source, VisionRequest,
)
from backend.ai.execution import AIExecutor, RetryableRejection
from backend.ai.interfaces import StructuredProvider
from backend.ai.offline import (
    OFFLINE_PROFILE, FixtureEmbeddingProvider, FixtureStructuredProvider, FixtureVisionProvider,
)
from backend.core.exceptions import AIProviderError, AIResponseError

pytestmark = pytest.mark.unit
TASK = dict(task="capacity", task_version="1", schema_version="1", instructions="Read capacity")
SOURCE = Source(source_id="slide-3", text="100 TB usable")
REQUEST = GenerationRequest(**TASK, sources=(SOURCE,))
ANSWER = '{"tb":100,"evidence":[{"source_id":"slide-3","quote":"100 TB usable"}]}'


class Capacity(GroundedOutput):
    tb: int


@pytest.fixture
def offline(monkeypatch):
    # Initialize the Windows event loop before guarding network sockets.
    with asyncio.Runner() as runner:
        runner.get_loop()
        attempts = []

        def blocked(*args, **kwargs):
            attempts.append(True)
            pytest.fail("Unexpected network access in offline AI acceptance")

        with monkeypatch.context() as patch:
            for key in tuple(os.environ):
                if key.startswith("AI_") or key.endswith("_API_KEY"):
                    patch.delenv(key)
            patch.setattr(socket, "getaddrinfo", blocked)
            for method in ("connect", "connect_ex", "sendto"):
                patch.setattr(socket.socket, method, blocked)
            yield runner.run
            assert not attempts


def test_slide_to_grounded_answer_and_embedding(offline):
    image = Image.new("RGB", (180, 40), "white")
    ImageDraw.Draw(image).text((5, 5), SOURCE.text, fill="black")
    data = BytesIO()
    image.save(data, "PNG")
    slide = VisionRequest(**TASK, source_id=SOURCE.source_id, location="slide", number=3,
                          media_type="image/png", image=data.getvalue())
    note = Observation(text=SOURCE.text, region=Region(left=0, top=0, right=1, bottom=1))
    executor = AIExecutor()
    vision = offline(executor.observe(FixtureVisionProvider(slide, (note,)), slide))
    source = Source(source_id=vision.source_id, text=vision.observations[0].text)
    request = GenerationRequest(**TASK, sources=(source,))
    provider: StructuredProvider = FixtureStructuredProvider(REQUEST, Capacity, ANSWER)
    answer = offline(executor.generate(provider, request, Capacity))
    assert answer.output.tb == 100
    assert answer.metadata.request_id == request.request_id
    citation, = answer.output.evidence
    batch = EmbeddingRequest(
        profile=OFFLINE_PROFILE, purpose="document",
        items=(Source(source_id=citation.source_id, text=citation.quote),),
    )
    vectors = offline(executor.embed(FixtureEmbeddingProvider(), batch))
    assert vectors.items[0].source_id == vision.source_id
    assert len(vectors.items[0].vector) == 1536
    assert executor.totals.attempts == 3
    for result in (vision, answer, vectors):
        assert result.metadata.provider == "offline"
        with pytest.raises(AIResponseError):
            result.require_live()


@pytest.mark.parametrize("change", [
    {"task": "other"}, {"task_version": "2"}, {"schema_version": "2"},
    {"instructions": "Other"}, {"sources": (Source(source_id="slide-3", text="200 TB"),)},
    {"sources": (Source(source_id="slide-4", text=SOURCE.text),)},
])
def test_fixture_identity(offline, change):
    provider = FixtureStructuredProvider(REQUEST, Capacity, ANSWER)
    with pytest.raises(AIProviderError):
        offline(provider.generate(REQUEST.model_copy(update=change), Capacity))


def test_wrong_schema(offline):
    provider = FixtureStructuredProvider(REQUEST, Capacity, ANSWER)
    with pytest.raises(AIProviderError):
        offline(provider.generate(REQUEST, GroundedOutput))


@pytest.mark.parametrize("content", [
    "incomplete", ANSWER.replace("100 TB", "500 TB"), ANSWER.replace("slide-3", "slide-9"),
    ANSWER.replace("100,", '"100",'), ANSWER.replace('"tb":', '"simulated":false,"tb":'),
])
def test_invalid_replies_fail_without_retry(offline, content):
    executor = AIExecutor()
    provider = FixtureStructuredProvider(REQUEST, Capacity, content)
    with pytest.raises(AIResponseError):
        offline(executor.generate(provider, REQUEST, Capacity))
    assert executor.totals.attempts == 1


def test_rejection_then_replay(offline):
    fixture = FixtureStructuredProvider(REQUEST, Capacity, ANSWER.encode())

    class RejectOnce:
        rejected = False

        async def generate(self, request, output_type):
            if not self.rejected:
                self.rejected = True
                raise RetryableRejection()
            return await fixture.generate(request, output_type)

    request = REQUEST.model_copy(update={"request_id": uuid4()})
    executor = AIExecutor(jitter=lambda: 0)
    result = offline(executor.generate(RejectOnce(), request, Capacity))
    assert result.metadata.request_id == request.request_id
    assert result.metadata.attempts == 2
    assert result.metadata.simulated
    assert result.output.tb == 100
