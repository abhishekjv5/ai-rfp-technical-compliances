import asyncio
import json

import httpx
import pytest

from backend.ai.config import AISettings
from backend.ai.gemini_pilot import ROUTE, URL, Capacity, GeminiPilot, run, sample
from backend.core.exceptions import AIProviderError, AIResponseError

pytestmark = pytest.mark.unit
KEY = "synthetic-only"
ANSWER = {"usable_tb": 100, "evidence": [{"source_id": "sample", "quote": "Usable capacity is 100 TB."}]}


def settings(**changes):
    return AISettings(_env_file=None, **(dict(enabled=True, generation=ROUTE, generation_key=KEY) | changes))


def reply(answer=ANSWER, reason="STOP"):
    return {"candidates": [{"finishReason": reason, "content": {"parts": [{"text": json.dumps(answer)}]}}],
            "usageMetadata": {"promptTokenCount": 22, "candidatesTokenCount": 14, "thoughtsTokenCount": 5}}


def test_offline_default(monkeypatch):
    monkeypatch.setattr("backend.ai.gemini_pilot.load_ai_settings", lambda: pytest.fail("loaded live settings"))
    assert asyncio.run(run()).metadata.simulated


def test_rest_contract():
    def handler(req):
        assert req.method == "POST" and str(req.url) == URL
        assert req.headers["x-goog-api-key"] == KEY and KEY.encode() not in req.content
        payload = json.loads(req.content)
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        assert "usable_tb" in payload["generationConfig"]["responseJsonSchema"]["required"]
        assert payload["generationConfig"]["responseJsonSchema"]["properties"]["evidence"]["maxItems"] == 1
        return httpx.Response(200, json=reply())

    provider = GeminiPilot(settings(), transport=httpx.MockTransport(handler))
    result = asyncio.run(provider.generate(sample(), Capacity))
    assert result.output.usable_tb == 100
    assert result.metadata.usage.output_tokens == 19
    assert result.metadata.simulated


@pytest.mark.parametrize("change", [{"enabled": False}, {"generation_key": None},
                                    {"generation": ROUTE.model_copy(update={"model": "other"})}])
def test_disabled(change):
    provider = GeminiPilot(settings(**change), transport=httpx.MockTransport(lambda _: pytest.fail("sent")))
    with pytest.raises(AIProviderError):
        asyncio.run(provider.generate(sample(), Capacity))


def test_custom_content_blocked():
    provider = GeminiPilot(settings(), transport=httpx.MockTransport(lambda _: pytest.fail("sent")))
    with pytest.raises(AIProviderError):
        asyncio.run(provider.generate(sample().model_copy(update={"instructions": "other"}), Capacity))


@pytest.mark.parametrize("body", [{}, reply(reason="MAX_TOKENS"), reply(reason="SAFETY"),
                                  reply({"usable_tb": 100, "evidence": [{"source_id": "sample", "quote": "fake"}]})])
def test_rejected_replies(body):
    provider = GeminiPilot(settings(), transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)))
    with pytest.raises(AIResponseError):
        asyncio.run(provider.generate(sample(), Capacity))


@pytest.mark.parametrize("status", [302, 403, 429, 503])
def test_safe_failure(status):
    calls = []
    def handler(req):
        calls.append(req.url)
        return httpx.Response(status, text=KEY, headers={"location": "https://example.org"})
    with pytest.raises(AIProviderError) as exc:
        asyncio.run(GeminiPilot(settings(), transport=httpx.MockTransport(handler)).generate(sample(), Capacity))
    assert KEY not in str(exc.value) and len(calls) == 1


def test_explicit_lite_pilot_preserves_primary():
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(200, json=reply())

    config = settings()
    for lite in (True, False):
        adapter = GeminiPilot(config, flash_lite=lite, transport=httpx.MockTransport(handler))
        result = asyncio.run(adapter.generate(sample(), Capacity))
        assert result.metadata.requested_model == ("gemini-3.5-flash-lite" if lite else ROUTE.model)
        assert adapter.http_status == 200
    assert calls == [URL.replace("gemini-3.8-flash", "gemini-3.5-flash-lite"), URL]
    assert config.generation == ROUTE
