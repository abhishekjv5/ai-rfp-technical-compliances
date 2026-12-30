import json
from uuid import uuid4

import pytest

from backend.ai.contracts import GenerationRequest, GroundedOutput, Metadata, Source
from backend.ai.responses import MAX_RESPONSE_BYTES, parse_generation_response
from backend.core.exceptions import AIResponseError

pytestmark = pytest.mark.unit


class Capacity(GroundedOutput):
    capacity: int


REQUEST = GenerationRequest(
    task="capacity", task_version="1", schema_version="1", instructions="Extract capacity.",
    sources=(Source(source_id="a", text="100 TB usable"), Source(source_id="b", text="120 TB raw")),
)
META = Metadata(request_id=REQUEST.request_id, provider="fixture", requested_model="m1",
                elapsed_ms=3, attempts=1, simulated=True)
ANSWER = {"capacity": 100, "evidence": [{"source_id": "a", "quote": "100 TB usable"}]}
JSON = json.dumps(ANSWER)


def parse(content, metadata=META):
    return parse_generation_response(content, request=REQUEST, output_type=Capacity, metadata=metadata)


@pytest.mark.parametrize("content", [JSON, JSON.encode(), "\n" + JSON + "\n"])
def test_valid_content(content):
    result = parse(content)
    assert isinstance(result.output, Capacity)
    assert result.output.capacity == 100
    assert result.output.evidence[0].quote == "100 TB usable"
    assert result.metadata == META
    with pytest.raises(AIResponseError):
        result.require_live()


@pytest.mark.parametrize("content", [
    None, "", " ", b"\xff", JSON[:-1], JSON + JSON, "null", "[]", "true",
    "~~~json\n" + JSON + "\n~~~", "Answer: " + JSON,
    '{"capacity":1,' + JSON[1:],
    JSON.replace('"quote":', r'"qu\u006fte":"other","quote":'),
    "[" * 2000 + "]" * 2000,
    JSON.replace("100,", "NaN,"), JSON.replace("100,", "1e9999,"),
    JSON.replace("100,", "Infinity,"),
])
def test_invalid_wire_format(content):
    with pytest.raises(AIResponseError):
        parse(content)


@pytest.mark.parametrize("payload", [
    {"capacity": 100}, {"evidence": ANSWER["evidence"]}, ANSWER | {"capacity": "100"},
    ANSWER | {"capacity": True}, ANSWER | {"evidence": []},
    ANSWER | {"metadata": {"simulated": False}}, ANSWER | {"unrecognized": 1},
    ANSWER | {"evidence": [{"source_id": "a", "quote": "100 TB", "extra": 1}]},
    ANSWER | {"evidence": [{"source_id": "b", "quote": "100 TB"}]},
    ANSWER | {"evidence": [{"source_id": "unknown", "quote": "100 TB"}]},
    ANSWER | {"evidence": [{"source_id": "a", "quote": "100 TB raw"}]},
    ANSWER | {"evidence": [{"source_id": "a", "quote": "  "}]},
])
def test_invalid_payload(payload):
    with pytest.raises(AIResponseError):
        parse(json.dumps(payload))


def test_all_references_checked():
    citations = ANSWER["evidence"] + [{"source_id": "b", "quote": "120 TB raw"}]
    assert len(parse(json.dumps(ANSWER | {"evidence": citations})).output.evidence) == 2
    citations[-1]["quote"] = "120 TB usable"
    with pytest.raises(AIResponseError):
        parse(json.dumps(ANSWER | {"evidence": citations}))


def test_unrelated_request():
    with pytest.raises(AIResponseError):
        parse(JSON, META.model_copy(update={"request_id": uuid4()}))


def test_size_limit():
    assert parse(JSON.ljust(MAX_RESPONSE_BYTES)).output.capacity == 100
    for data in (b"x" * (MAX_RESPONSE_BYTES + 1), "\u20ac" * (MAX_RESPONSE_BYTES // 2)):
        with pytest.raises(AIResponseError):
            parse(data)


def test_failure_does_not_retain_validation_exception():
    with pytest.raises(AIResponseError) as error:
        parse(json.dumps(ANSWER | {"capacity": "sensitive-synthetic-value"}))
    assert "sensitive-synthetic-value" not in str(error.value)
    assert error.value.__context__ is None
    assert error.value.details == {}
