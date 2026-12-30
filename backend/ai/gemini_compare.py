"""Explicit synthetic comparison or single 503 fallback. No document inputs."""

import argparse
import asyncio
import time

from backend.ai.config import load_ai_settings
from backend.ai.execution import AIExecutor, Limits
from backend.ai.gemini_cases import Assessment, CASES, batch
from backend.ai.gemini_pilot import GeminiPilot, LITE, ROUTE
from backend.core.exceptions import AIProviderError, AIResponseError


def score(output: Assessment):
    items = {e.source_id: e for e in output.evidence}
    if len(output.evidence) != len(CASES) or set(items) != {case[0] for case in CASES}:
        raise AIResponseError()
    return {key: (items[key].verdict == verdict, items[key].quote == quote)
            for key, _, _, quote, verdict in CASES}


async def evaluate(settings, mode, *, transport=None):
    if mode not in ("compare", "fallback", "primary"):
        raise ValueError("Unknown evaluation mode.")
    executor = AIExecutor(Limits(attempts=1))
    request = batch()
    outcomes = []
    for model in (ROUTE, LITE):
        adapter = GeminiPilot(settings, flash_lite=model == LITE, transport=transport)
        print("Requesting", model.model, flush=True)
        start = time.monotonic()
        passed = False
        try:
            result = await executor.generate(adapter, request, Assessment)
            if transport is None:
                result.require_live()
            marks = score(result.output)
            passed = all(a and b for a, b in marks.values())
            print("Correct decisions:", sum(a for a, _ in marks.values()), "/", len(marks))
            print("Exact decisive quotes:", sum(b for _, b in marks.values()), "/", len(marks))
            for case, (decision, quote) in marks.items():
                print(case, "decision", decision, "citation", quote)
            print("Tokens:", result.metadata.usage.model_dump_json())
        except AIResponseError:
            print("Invalid response or unverified evidence.")
        except AIProviderError:
            print("Request unavailable.")
        status = adapter.http_status
        print("HTTP:", status or "no response", "Elapsed ms:", round((time.monotonic()-start)*1000), flush=True)
        outcomes.append(passed)
        if mode != "compare" and not (mode == "fallback" and model == ROUTE and status == 503):
            break
    return all(outcomes) if mode == "compare" else outcomes[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--mode", choices=("primary", "fallback", "compare"), default="primary")
    args = parser.parse_args()
    try:
        ok = asyncio.run(evaluate(load_ai_settings(), args.mode))
    except AIProviderError:
        parser.exit(1, "Invalid AI configuration.\n")
    if not ok:
        parser.exit(1, "Evaluation incomplete or a check failed.\n")


if __name__ == "__main__":
    main()
