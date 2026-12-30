"""Shared execution controls for one event loop. SDK retries must be disabled."""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import TypeVar

from pydantic import Field

from backend.ai.contracts import (
    Contract, EmbeddingRequest, EmbeddingResult, GenerationRequest, GenerationResult,
    Output, Result, Usage, VisionRequest, VisionResult,
)
from backend.ai.interfaces import EmbeddingProvider, StructuredProvider, VisionProvider
from backend.core.exceptions import AIProviderError, AIResponseError


class RetryableRejection(AIProviderError):
    """Only for transient rejections known to be unprocessed and unbilled."""


class DeadlineExceeded(AIProviderError):
    error_code = "AI_TIMEOUT"


class BudgetExceeded(AIProviderError):
    error_code = "AI_BUDGET_EXCEEDED"


class Limits(Contract):
    concurrency: int = Field(default=4, ge=1, le=128)
    attempts: int = Field(default=3, ge=1, le=10)
    timeout: float = Field(default=30, gt=0)
    deadline: float = Field(default=90, gt=0)
    backoff: float = Field(default=0.5, gt=0)
    max_backoff: float = Field(default=8, gt=0)
    tokens: int | None = Field(default=None, ge=0)
    usd: Decimal | None = Field(default=None, ge=0)


class Reservation(Contract):
    """Upper bounds from trusted application code, never from the model."""
    tokens: int = Field(gt=0)
    usd: Decimal = Field(gt=0)


@dataclass(frozen=True)
class Totals:
    attempts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)
    unknown_tokens: int = 0
    unknown_cost: int = 0
    held_tokens: int = 0
    held_usd: Decimal = Decimal(0)


R = TypeVar("R", bound=Result)


class AIExecutor:
    """Share one instance across calls in a budget scope. Totals are process-local."""

    def __init__(
        self, limits: Limits = Limits(), *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
    ):
        self.limits = limits
        self._clock, self._sleep, self._jitter = clock, sleep, jitter
        self._slots = asyncio.Semaphore(limits.concurrency)
        self._totals = Totals()

    @property
    def totals(self) -> Totals:
        return self._totals

    def _reserve(self, bound: Reservation | None) -> None:
        t, limits = self._totals, self.limits
        tokens = bound.tokens if bound else 0
        usd = bound.usd if bound else Decimal(0)
        if limits.tokens is not None and (
            not bound or t.input_tokens + t.output_tokens + t.held_tokens + tokens > limits.tokens
        ):
            raise BudgetExceeded()
        if limits.usd is not None and (
            not bound or t.cost_usd + t.held_usd + usd > limits.usd
        ):
            raise BudgetExceeded()
        self._totals = replace(t, attempts=t.attempts + 1,
                               held_tokens=t.held_tokens + tokens, held_usd=t.held_usd + usd)

    def _settle(self, bound: Reservation | None, usage: Usage) -> None:
        t = self._totals
        incomplete = usage.input_tokens is None or usage.output_tokens is None
        unknown_cost = usage.cost_usd is None
        inputs, outputs = usage.input_tokens or 0, usage.output_tokens or 0
        # Keep the unused portion reserved on partial reports. Never count it as paid.
        released = min(bound.tokens, inputs + outputs) if bound and incomplete else 0
        self._totals = Totals(
            attempts=t.attempts,
            input_tokens=t.input_tokens + inputs,
            output_tokens=t.output_tokens + outputs,
            cost_usd=t.cost_usd + (usage.cost_usd or Decimal(0)),
            unknown_tokens=t.unknown_tokens + int(incomplete),
            unknown_cost=t.unknown_cost + int(unknown_cost),
            held_tokens=t.held_tokens - (bound.tokens if bound and not incomplete else released),
            held_usd=t.held_usd - (bound.usd if bound and not unknown_cost else Decimal(0)),
        )

    async def _run(
        self, call: Callable[[], Awaitable[R]], validate: Callable[[R], R],
        bound: Reservation | None,
    ) -> R:
        start = self._clock()
        end = start + self.limits.deadline
        try:
            async with asyncio.timeout(self.limits.deadline):
                for attempt in range(1, self.limits.attempts + 1):
                    async with self._slots:
                        now = self._clock()
                        if now >= end:
                            raise DeadlineExceeded()
                        self._reserve(bound)
                        usage = Usage()
                        try:
                            async with asyncio.timeout(self.limits.timeout):
                                result = await call()
                            usage = result.metadata.usage or usage
                        except RetryableRejection:
                            usage = Usage(input_tokens=0, output_tokens=0, cost_usd=Decimal(0))
                        else:
                            finished = self._clock()
                            if finished >= min(end, now + self.limits.timeout):
                                raise DeadlineExceeded()
                            validate(result)
                            metadata = result.metadata.model_copy(update={
                                "attempts": attempt, "elapsed_ms": int((finished - start) * 1000),
                            })
                            return result.model_copy(update={"metadata": metadata})
                        finally:
                            self._settle(bound, usage)
                    if attempt == self.limits.attempts:
                        break
                    cap = min(self.limits.max_backoff, self.limits.backoff * 2 ** (attempt - 1))
                    delay = self._jitter() * cap
                    if self._clock() + delay >= end:
                        raise DeadlineExceeded()
                    await self._sleep(delay)
        except TimeoutError:
            raise DeadlineExceeded() from None
        except (AIResponseError, DeadlineExceeded, BudgetExceeded):
            raise
        except Exception:
            # Never expose raw provider errors, credentials or request bodies.
            pass
        raise AIProviderError()

    async def generate(
        self, provider: StructuredProvider, request: GenerationRequest,
        output_type: type[Output], *, bound: Reservation | None = None,
    ) -> GenerationResult[Output]:
        def validate(result: GenerationResult[Output]) -> GenerationResult[Output]:
            if not isinstance(result.output, output_type):
                raise AIResponseError()
            return result.validate_for(request)

        return await self._run(lambda: provider.generate(request, output_type), validate, bound)

    async def observe(
        self, provider: VisionProvider, request: VisionRequest, *, bound: Reservation | None = None,
    ) -> VisionResult:
        return await self._run(lambda: provider.observe(request), lambda r: r.validate_for(request), bound)

    async def embed(
        self, provider: EmbeddingProvider, request: EmbeddingRequest, *, bound: Reservation | None = None,
    ) -> EmbeddingResult:
        return await self._run(lambda: provider.embed(request), lambda r: r.validate_for(request), bound)
