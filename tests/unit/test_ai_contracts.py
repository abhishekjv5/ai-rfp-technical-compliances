from inspect import iscoroutinefunction
from io import BytesIO

import pytest
from PIL import Image
from pydantic import ValidationError

from backend.ai.contracts import (
    Embedding, EmbeddingRequest, EmbeddingResult, Evidence, GenerationRequest,
    GenerationResult, GroundedOutput, Metadata, Observation, Region, Source,
    Usage, VisionRequest, VisionResult,
)
from backend.ai.interfaces import EmbeddingProvider, StructuredProvider, VisionProvider
from backend.core.exceptions import AIResponseError

pytestmark = pytest.mark.unit
TASK = dict(task="capacity", task_version="1", schema_version="1", instructions="Extract capacity")
SOURCES = (Source(source_id="a", text="100 TB usable"), Source(source_id="b", text="120 TB raw"))
VECTOR = (1.0,) + (0.0,) * 1535


class Capacity(GroundedOutput):
    value: int


def metadata(request, simulated=True):
    return Metadata(request_id=request.request_id, provider="fixture", requested_model="test",
                    elapsed_ms=1, attempts=1, simulated=simulated)


def test_async_interfaces():
    for method in (EmbeddingProvider.embed, VisionProvider.observe, StructuredProvider.generate):
        assert iscoroutinefunction(method)


def test_frozen_and_private():
    request = GenerationRequest(**TASK, sources=SOURCES)
    with pytest.raises(ValidationError):
        request.task = "other"
    assert "100 TB" not in repr(request)
    assert "Extract capacity" not in repr(request)
    assert GenerationRequest.model_validate_json(request.model_dump_json()) == request
    with pytest.raises(ValidationError):
        GenerationRequest(**TASK, sources=SOURCES, endpoint="unexpected")


@pytest.mark.parametrize("text", [" ", "", "x" * 16001])
def test_source_bounds(text):
    with pytest.raises(ValidationError):
        Source(source_id="a", text=text)


def test_usage():
    assert Usage().cost_usd is None
    assert Usage(input_tokens=0).input_tokens == 0
    with pytest.raises(ValidationError):
        Usage(output_tokens=-1)


def test_duplicate_sources():
    with pytest.raises(ValidationError):
        GenerationRequest(**TASK, sources=SOURCES * 2)
    with pytest.raises(ValidationError):
        EmbeddingRequest(profile="test", purpose="query", items=SOURCES * 2)


def test_grounded_result():
    request = GenerationRequest(**TASK, sources=SOURCES)
    output = Capacity(value=100, evidence=(Evidence(source_id="a", quote="100 TB"),))
    result = GenerationResult[Capacity](metadata=metadata(request), output=output)
    assert result.validate_for(request).output.value == 100
    with pytest.raises(AIResponseError):
        result.require_live()
    with pytest.raises(AIResponseError):
        result.validate_for(GenerationRequest(**TASK, sources=SOURCES))
    with pytest.raises(ValidationError):
        Capacity(value="100", evidence=output.evidence)


@pytest.mark.parametrize("source,quote", [("missing", "100 TB"), ("a", "120 TB"), ("b", "invented")])
def test_invalid_evidence(source, quote):
    request = GenerationRequest(**TASK, sources=SOURCES)
    output = Capacity(value=100, evidence=(Evidence(source_id=source, quote=quote),))
    with pytest.raises(AIResponseError):
        GenerationResult[Capacity](metadata=metadata(request), output=output).validate_for(request)


@pytest.mark.parametrize("value", [0.0, float("nan"), float("inf"), float("-inf")])
def test_invalid_numbers(value):
    with pytest.raises(ValidationError):
        Embedding(source_id="a", vector=(value,) * 1536)


def test_dimensions():
    with pytest.raises(ValidationError):
        Embedding(source_id="a", vector=VECTOR[:-1])
    with pytest.raises(ValidationError):
        EmbeddingRequest(profile="test", purpose="document", items=SOURCES, dimensions=768)


@pytest.mark.parametrize("ids", ["ab", "ba", "aa", "a", "abc"])
def test_batch_alignment(ids):
    request = EmbeddingRequest(profile="test", purpose="document", items=SOURCES)
    items = tuple(Embedding(source_id=i, vector=VECTOR) for i in ids)
    response = EmbeddingResult(profile="test", metadata=metadata(request), items=items)
    if ids == "ab":
        assert response.validate_for(request) is response
        with pytest.raises(AIResponseError):
            EmbeddingResult(profile="other", metadata=metadata(request), items=items).validate_for(request)
    else:
        with pytest.raises(AIResponseError):
            response.validate_for(request)


@pytest.mark.parametrize("codec", ["JPEG", "PNG"])
def test_vision(codec):
    data = BytesIO()
    Image.new("RGB", (12, 10)).save(data, codec)
    crop = Region(left=0, top=0, right=0.5, bottom=1)
    location = dict(source_id="s", location="slide", number=1)
    request = VisionRequest(**TASK, **location, crop=crop, image=data.getvalue(),
                            media_type="image/" + codec.lower())
    assert VisionRequest.model_validate_json(request.model_dump_json()) == request
    def result(region, number=1):
        observation = Observation(text="100 TB", region=region)
        return VisionResult(metadata=metadata(request, False), source_id="s", location="slide",
                            number=number, observations=(observation,))
    result(crop).validate_for(request).require_live()
    with pytest.raises(AIResponseError):
        result(crop, 2).validate_for(request)
    with pytest.raises(AIResponseError):
        result(Region(left=0, top=0, right=1, bottom=1)).validate_for(request)
    with pytest.raises(ValidationError):
        VisionRequest(**TASK, **location, image=data.getvalue(),
                      media_type="image/jpeg" if codec == "PNG" else "image/png")


def test_invalid_region():
    with pytest.raises(ValidationError):
        Region(left=1, top=0, right=1, bottom=1)
