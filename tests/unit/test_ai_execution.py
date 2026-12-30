import asyncio
from decimal import Decimal
from io import BytesIO
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from PIL import Image

from backend.ai.contracts import (
    EmbeddingRequest, GenerationRequest, GroundedOutput, Metadata,
    Source, Usage, VisionRequest,
)
from backend.ai.execution import (
    AIExecutor, BudgetExceeded, DeadlineExceeded, Limits, Reservation, RetryableRejection,
)
from backend.ai.offline import OFFLINE_PROFILE, FixtureEmbeddingProvider, FixtureVisionProvider
from backend.ai.responses import parse_generation_response
from backend.core.exceptions import AIProviderError, AIResponseError

pytestmark = pytest.mark.unit
ITEMS = (Source(source_id="s", text="100 TB"),)
REQ = EmbeddingRequest(profile=OFFLINE_PROFILE, purpose="query", items=ITEMS)
BOUND = Reservation(tokens=10, usd=Decimal("0.10"))
TASK = dict(task="capacity", task_version="1", schema_version="1", instructions="Read")


class Clock:
    now = 0.0

    def __init__(self):
        self.delays = []

    async def sleep(self, delay):
        self.delays.append(delay)
        self.now += delay

    def executor(self, **kwargs):
        return AIExecutor(Limits(**kwargs), clock=lambda: self.now,
                          sleep=self.sleep, jitter=lambda: 0.5)


def response(usage=None):
    result = asyncio.run(FixtureEmbeddingProvider().embed(REQ))
    metadata = result.metadata.model_copy(update={"usage": usage})
    return result.model_copy(update={"metadata": metadata})


def test_backoff_and_accounting():
    clock = Clock()
    executor = clock.executor(tokens=10, usd=BOUND.usd, max_backoff=0.75)
    usage = Usage(input_tokens=3, output_tokens=2, cost_usd=Decimal("0.02"))
    provider = AsyncMock()
    provider.embed.side_effect = [RetryableRejection(), RetryableRejection(), response(usage)]
    result = asyncio.run(executor.embed(provider, REQ, bound=BOUND))
    assert clock.delays == [0.25, 0.375]
    assert result.metadata.elapsed_ms == 625
    assert result.metadata.attempts == executor.totals.attempts == 3
    assert result.metadata.simulated
    assert executor.totals.input_tokens == 3
    assert executor.totals.output_tokens == 2
    assert executor.totals.cost_usd == Decimal("0.02")
    assert executor.totals.held_usd == executor.totals.held_tokens == 0
    assert executor.totals.unknown_cost == 0


@pytest.mark.parametrize("failure,expected,count", [
    (RetryableRejection(), AIProviderError, 3),
    (AIResponseError(), AIResponseError, 1),
    (AIProviderError("private"), AIProviderError, 1),
    (RuntimeError("private"), AIProviderError, 1),
    (TimeoutError(), DeadlineExceeded, 1),
])
def test_failures(failure, expected, count):
    provider = AsyncMock()
    provider.embed.side_effect = failure
    executor = Clock().executor()
    with pytest.raises(expected) as error:
        asyncio.run(executor.embed(provider, REQ))
    assert "private" not in str(error.value)
    assert provider.embed.await_count == count


def test_no_backoff_beyond_deadline():
    clock = Clock()
    provider = AsyncMock()
    provider.embed.side_effect = RetryableRejection()
    with pytest.raises(DeadlineExceeded):
        asyncio.run(clock.executor(deadline=0.2).embed(provider, REQ))
    assert not clock.delays


@pytest.mark.parametrize("limits", [Limits(timeout=0.01), Limits(deadline=0.01)])
def test_real_timer_cancels_blocked_call(limits):
    async def blocked(request):
        await asyncio.Event().wait()

    provider = AsyncMock()
    provider.embed.side_effect = blocked
    executor = AIExecutor(limits)
    with pytest.raises(DeadlineExceeded):
        asyncio.run(executor.embed(provider, REQ, bound=BOUND))
    assert executor.totals.held_usd == BOUND.usd
    assert executor.totals.unknown_cost == 1
    assert executor.totals.attempts == 1


@pytest.mark.parametrize("limits", [Limits(tokens=10), Limits(usd=BOUND.usd)])
def test_budget_requires_reservation_and_retains_unknown(limits):
    executor = AIExecutor(limits)
    provider = AsyncMock()
    provider.embed.return_value = response(Usage(input_tokens=3))
    with pytest.raises(BudgetExceeded):
        asyncio.run(executor.embed(provider, REQ))
    asyncio.run(executor.embed(provider, REQ, bound=BOUND))
    with pytest.raises(BudgetExceeded):
        asyncio.run(executor.embed(provider, REQ, bound=BOUND))
    assert executor.totals.held_tokens == 7
    assert executor.totals.unknown_tokens == 1
    assert provider.embed.await_count == 1


def test_concurrency_and_cancellation():
    async def scenario():
        started = asyncio.Event()
        executor = AIExecutor(Limits(concurrency=1))
        provider = AsyncMock()

        async def blocked(request):
            started.set()
            await asyncio.Event().wait()

        provider.embed.side_effect = blocked
        first = asyncio.create_task(executor.embed(provider, REQ, bound=BOUND))
        await started.wait()
        second = asyncio.create_task(executor.embed(FixtureEmbeddingProvider(), REQ))
        await asyncio.sleep(0)
        assert executor.totals.attempts == 1
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        await second
        assert executor.totals.attempts == 2
        assert executor.totals.held_tokens == 10

    asyncio.run(asyncio.wait_for(scenario(), 2))


def test_simultaneous_reservations():
    async def scenario():
        executor = AIExecutor(Limits(tokens=10))
        provider = AsyncMock()
        started = asyncio.Event()

        async def blocked(request):
            started.set()
            await asyncio.Event().wait()

        provider.embed.side_effect = blocked
        first = asyncio.create_task(executor.embed(provider, REQ, bound=BOUND))
        await started.wait()
        with pytest.raises(BudgetExceeded):
            await executor.embed(provider, REQ, bound=BOUND)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
    asyncio.run(asyncio.wait_for(scenario(), 2))


def test_vision():
    data = BytesIO()
    Image.new("RGB", (8, 8)).save(data, "PNG")
    request = VisionRequest(**TASK, image=data.getvalue(), media_type="image/png",
                            source_id="s", location="page", number=1)
    provider = FixtureVisionProvider(request, ())
    result = asyncio.run(AIExecutor().observe(provider, request))
    assert result.metadata.simulated


def test_generation_revalidates():
    request = GenerationRequest(**TASK, sources=ITEMS)
    metadata = Metadata(request_id=request.request_id, provider="fixture", requested_model="m",
                        elapsed_ms=0, attempts=1, simulated=True)
    provider = AsyncMock()
    provider.generate.return_value = parse_generation_response(
        '{"evidence":[{"source_id":"s","quote":"100 TB"}]}',
        request=request, output_type=GroundedOutput, metadata=metadata,
    )
    executor = AIExecutor()
    assert asyncio.run(executor.generate(provider, request, GroundedOutput)).metadata.simulated
    other = request.model_copy(update={"request_id": uuid4()})
    with pytest.raises(AIResponseError):
        asyncio.run(executor.generate(provider, other, GroundedOutput))

    class OtherOutput(GroundedOutput):
        description: str

    with pytest.raises(AIResponseError):
        asyncio.run(executor.generate(provider, request, OtherOutput))


def test_late_result_still_charged():
    clock = Clock()
    executor = clock.executor(timeout=1)
    result = response(Usage(input_tokens=3, output_tokens=1, cost_usd=Decimal("0.04")))

    async def late(request):
        clock.now += 2
        return result

    provider = AsyncMock()
    provider.embed.side_effect = late
    with pytest.raises(DeadlineExceeded):
        asyncio.run(executor.embed(provider, REQ, bound=BOUND))
    assert executor.totals.cost_usd == Decimal("0.04")
    assert executor.totals.held_usd == 0


def test_backoff_scheduler_overruns_deadline():
    clock = Clock()

    async def delayed_sleep(delay):
        clock.now += delay + 10

    executor = AIExecutor(Limits(deadline=1), clock=lambda: clock.now, sleep=delayed_sleep)
    provider = AsyncMock()
    provider.embed.side_effect = RetryableRejection()
    with pytest.raises(DeadlineExceeded):
        asyncio.run(executor.embed(provider, REQ))
    assert provider.embed.await_count == 1
