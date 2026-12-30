import asyncio
import json

import httpx
import pytest

from backend.ai.config import AISettings
from backend.ai.map_pdf import GEN, Labels, generate_map, reconcile
from backend.core.exceptions import AIResponseError, AIProviderError
from backend.services.pdf_map import build_map
from tests.unit.test_pdf_parser import make, stored
from backend.services.pdf_parser import parse_pdf

pytestmark = pytest.mark.unit


def pages():
    data = make("mixed", "scan", "text")
    return build_map(parse_pdf(stored(data), data))


def test_page_handling():
    mixed, scan, text = pages()
    assert mixed["action"] == "Inspect visuals"
    assert scan["action"] == "OCR recommended"
    assert text["action"] == "Native text"
    assert text["candidates"] and not scan["candidates"]


def test_repeated_margin_not_scan():
    data = make("mixed", "mixed", "mixed")
    doc = parse_pdf(stored(data), data)
    for block in doc.blocks:
        if block.kind == "image":
            region = block.location.geometry.region
            new = region.model_copy(update=dict(top=.02, bottom=.06, left=.1, right=.2))
            object.__setattr__(block.location.geometry, "region", new)
    assert all(p["recurring"] == 1 and p["action"] == "Native text" for p in build_map(doc))


def test_ai_coverage_and_citation():
    values = [dict(page=i, section="Storage", related=[], quotes=["100 TB usable"]) for i in (1, 2, 3)]
    def send(req):
        body = json.loads(req.content)
        assert body["contents"][0]["parts"][0]["inlineData"]["mimeType"] == "application/pdf"
        return httpx.Response(200, json={"candidates": [{"finishReason": "STOP",
            "content": {"parts": [{"text": json.dumps({"pages": values})}]}}]})
    settings = AISettings(_env_file=None, enabled=True, generation=GEN, generation_key="fixture")
    with pytest.raises(AIProviderError):
        asyncio.run(generate_map(settings, b"sample", pages(), transport=httpx.MockTransport(send)))
    result = asyncio.run(generate_map(settings, b"sample", pages(), authorized=True,
                                      transport=httpx.MockTransport(send)))
    assert result["pages"]["1"]["candidates"]
    assert result["pages"]["2"]["unmatched"] == 1
    with pytest.raises(AIResponseError):
        reconcile(Labels.model_validate_json(json.dumps({"pages": values[:1]})), pages())

