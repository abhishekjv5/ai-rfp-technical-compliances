import asyncio
import json

import httpx
import pytest

from backend.ai.config import AISettings
from backend.ai.gemini_cases import Assessment, CASES
from backend.ai.gemini_compare import evaluate, score
from backend.ai.gemini_pilot import ROUTE, URL
from backend.core.exceptions import AIResponseError

pytestmark = pytest.mark.unit


def decisions():
    return [{"source_id": k, "quote": q, "verdict": v} for k, _, _, q, v in CASES]


@pytest.mark.parametrize("mode,status,count,ok", [
    ("primary", 503, 1, False), ("fallback", 503, 2, True),
    ("fallback", 200, 1, True), ("fallback", 429, 1, False),
    ("fallback", 403, 1, False), ("fallback", 400, 1, False),
    ("fallback", None, 1, False), ("compare", 200, 2, True),
    ("compare", 503, 2, False), ("fallback", 204, 1, False),
])
def test_policy(mode, status, count, ok):
    calls = []
    def handler(req):
        calls.append(str(req.url))
        if len(calls) == 1 and status != 200:
            if status is None:
                raise httpx.ReadTimeout("timeout")
            return httpx.Response(status)
        answer = json.dumps({"evidence": decisions()})
        return httpx.Response(200, json={"candidates": [
            {"finishReason": "STOP", "content": {"parts": [{"text": answer}]}}
        ]})
    config = AISettings(_env_file=None, enabled=True, generation=ROUTE, generation_key="fixture")
    result = asyncio.run(evaluate(config, mode, transport=httpx.MockTransport(handler)))
    assert result is ok
    assert calls == [URL, URL.replace("3.8-flash", "3.5-flash-lite")][:count]


def test_wrong_or_duplicate():
    rows = decisions()
    rows[0]["quote"] = CASES[0][2]
    rows[0]["verdict"] = "compliant"
    assert score(Assessment(evidence=tuple(rows)))["capacity"] == (False, False)
    rows[0] = rows[1]
    with pytest.raises(AIResponseError):
        score(Assessment(evidence=tuple(rows)))
