import asyncio
import json

import httpx
import pytest

from backend.ai.config import AISettings
from backend.ai.semantic import EMB, GEN, Entry, GeminiSemantic, Group, Plan, analyze, materialize
from backend.core.exceptions import AIProviderError, AIResponseError

pytestmark = pytest.mark.unit

SOURCE = [Entry("500 TB", {}), Entry("Five years", {}), Entry("After RAID", {})]


def settings():
    return AISettings(_env_file=None, enabled=True, generation=GEN, embeddings=EMB,
                      generation_key="fake1", embeddings_key="fake2")


def test_authorization():
    with pytest.raises(AIProviderError):
        GeminiSemantic(settings())


@pytest.mark.parametrize("ids", [(1, 2), (1, 1, 3), (0, 2, 3), (1, 2, 4), (2, 1, 3)])
def test_reject_bad_coverage(ids):
    with pytest.raises(AIResponseError):
        materialize(SOURCE, Plan(groups=(Group(ids=ids, context=()),)))


@pytest.mark.parametrize("mode", ["ok", "missing", "zero", "wrong_size", "cut", "quota", "truncated"])
def test_gemini_requests(mode):
    calls = []

    def respond(req):
        calls.append(req)
        body = json.loads(req.content)
        if len(calls) == 1:
            assert req.url.path.endswith(GEN.model + ":generateContent")
            assert req.headers["x-goog-api-key"] == "fake1"
            assert body["contents"][0]["parts"][0]["inlineData"]["mimeType"] == "application/pdf"
            plan = {"groups": [{"ids": [1, 3], "context": []}, {"ids": [2], "context": [1]}]}
            return httpx.Response(200, json={"candidates": [{
                "finishReason": "MAX_TOKENS" if mode == "cut" else "STOP",
                "content": {"parts": [{"text": json.dumps(plan)}]},
            }]})
        assert req.url.path.endswith(EMB.model + ":batchEmbedContents")
        assert req.headers["x-goog-api-key"] == "fake2"
        assert body["requests"][0]["outputDimensionality"] == 1536
        assert body["requests"][0]["content"]["parts"][0]["text"] == "title: none | text: 500 TB\nAfter RAID"
        if mode == "quota":
            return httpx.Response(429)
        item = {"values": [0.0 if mode == "zero" else 0.02] * (3 if mode == "wrong_size" else 1536),
                "statistics": {"truncated": mode == "truncated"}}
        return httpx.Response(200, json={"embeddings": [item] * (1 if mode == "missing" else 2)})

    provider = GeminiSemantic(settings(), authorized=True, transport=httpx.MockTransport(respond))
    if mode != "ok":
        with pytest.raises(AIProviderError):
            asyncio.run(analyze(provider, SOURCE, b"pdf"))
        assert len(calls) == (1 if mode == "cut" else 2)
        return
    request, refs, result = asyncio.run(analyze(provider, SOURCE, b"pdf"))
    assert result.metadata.simulated and len(calls) == 2
    assert request.items[1].text == "500 TB\nFive years"
    assert refs[1][0]["context"]
    with pytest.raises(AIResponseError):
        result.require_live()
