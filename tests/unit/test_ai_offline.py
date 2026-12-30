import asyncio
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from backend.ai.contracts import EmbeddingRequest, Observation, Region, Source, VisionRequest
from backend.ai.interfaces import EmbeddingProvider, VisionProvider
from backend.ai.offline import OFFLINE_PROFILE, FixtureEmbeddingProvider, FixtureVisionProvider
from backend.core.exceptions import AIProviderError, AIResponseError

pytestmark = pytest.mark.unit
CROP = Region(left=0.25, top=0.5, right=0.75, bottom=1)
BOX = Region(left=0, top=0.25, right=1, bottom=0.75)
NOTE = Observation(text="Capacity", region=BOX, confidence=0.75)


def image(color="white"):
    stream = BytesIO()
    Image.new("RGB", (10, 10), color).save(stream, "PNG")
    return stream.getvalue()


def vision(**changes):
    values = dict(task="labels", task_version="1", schema_version="1",
                  instructions="Read labels", source_id="source", location="page",
                  number=2, media_type="image/png", image=image())
    return VisionRequest(**(values | changes))


@pytest.mark.parametrize("location", ["page", "slide"])
@pytest.mark.parametrize("crop", [None, CROP])
def test_image_coordinates(location, crop):
    request = vision(location=location, crop=crop)
    provider: VisionProvider = FixtureVisionProvider(request, (NOTE,))
    retry = request.model_copy(update={"request_id": uuid4()})
    result = asyncio.run(provider.observe(retry))
    assert result.metadata.request_id == retry.request_id
    assert (result.source_id, result.location, result.number) == ("source", location, 2)
    observation, = result.observations
    assert observation.text == NOTE.text
    assert observation.confidence == NOTE.confidence
    expected = Region(left=0.25, top=0.625, right=0.75, bottom=0.875) if crop else BOX
    assert observation.region == expected
    with pytest.raises(AIResponseError):
        result.require_live()


@pytest.mark.parametrize("change", [
    {"location": "slide"}, {"number": 3}, {"source_id": "other"},
    {"image": image("blue")}, {"crop": CROP}, {"schema_version": "2"},
    {"instructions": "Other task"},
])
def test_unmatched_fixture(change):
    provider = FixtureVisionProvider(vision(), (NOTE,))
    with pytest.raises(AIProviderError):
        asyncio.run(provider.observe(vision(**change)))


def test_empty_observations():
    request = vision()
    result = asyncio.run(FixtureVisionProvider(request, ()).observe(request))
    assert result.observations == ()


@pytest.mark.parametrize("size", [1, 3, 64])
def test_batch(size):
    provider: EmbeddingProvider = FixtureEmbeddingProvider()
    items = tuple(Source(source_id=str(i), text=f"disk {i}") for i in reversed(range(size)))
    request = EmbeddingRequest(profile=OFFLINE_PROFILE, purpose="document", items=items)
    result = asyncio.run(provider.embed(request))
    assert result.metadata.request_id == request.request_id
    assert result.profile == OFFLINE_PROFILE
    assert [item.source_id for item in result.items] == [s.source_id for s in items]
    assert all(len(item.vector) == 1536 for item in result.items)
    assert len({item.vector for item in result.items}) == size
    query = EmbeddingRequest(profile=OFFLINE_PROFILE, purpose="query",
                             items=(Source(source_id="q", text="disk 0"),))
    assert asyncio.run(provider.embed(query)).items[0].vector == result.items[-1].vector
    with pytest.raises(AIResponseError):
        result.require_live()


def test_profile_isolation():
    request = EmbeddingRequest(profile="other", purpose="query",
                               items=(Source(source_id="q", text="disk"),))
    with pytest.raises(AIProviderError):
        asyncio.run(FixtureEmbeddingProvider().embed(request))
