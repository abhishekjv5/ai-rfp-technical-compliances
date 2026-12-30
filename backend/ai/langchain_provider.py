"""LangChain text generation behind the portal's StructuredProvider interface."""

import json
from collections.abc import Callable
from dataclasses import dataclass

from langchain_core.messages import AIMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from langsmith import tracing_context

from backend.ai.contracts import (
    GenerationRequest, GenerationResult, GroundedOutput, Metadata, Output, Usage,
)
from backend.ai.responses import parse_generation_response
from backend.core.exceptions import AIProviderError, AIResponseError


@dataclass(frozen=True)
class ChatBinding:
    """Trusted adapter configuration. The transport owns provider-specific finish checks."""

    model: Runnable
    provider: str
    requested_model: str
    simulated: bool = True


_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "{instructions}"),
    ("human", "{sources}"),
])


class LangChainProvider:
    """Bind after authorization on each call. AIExecutor owns deadlines and retries."""

    def __init__(self, bind: Callable[[GenerationRequest, type[GroundedOutput]], ChatBinding]):
        self._bind = bind

    async def generate(
        self, request: GenerationRequest, output_type: type[Output],
    ) -> GenerationResult[Output]:
        try:
            with tracing_context(enabled=False):
                binding = self._bind(request, output_type)
                chain = _PROMPT | binding.model
                message = await chain.ainvoke({
                    "instructions": request.instructions,
                    "sources": json.dumps([s.model_dump() for s in request.sources]),
                })
        except (AIProviderError, AIResponseError):
            raise
        except Exception:
            # Provider SDK errors may contain request content or authorization details.
            pass
        else:
            return _validate(message, binding, request, output_type)
        raise AIProviderError()


def _validate(message, binding, request: GenerationRequest, output_type: type[Output]):
    if (not isinstance(message, AIMessage) or not isinstance(message.content, str)
            or message.tool_calls or message.invalid_tool_calls
            or message.additional_kwargs.get("refusal")):
        raise AIResponseError()
    info = message.response_metadata
    if info.get("finish_reason") not in (None, "stop", "STOP"):
        raise AIResponseError()
    try:
        tokens = message.usage_metadata or info.get("usage") or {}
        usage = Usage(input_tokens=tokens.get("input_tokens"),
                      output_tokens=tokens.get("output_tokens")) if tokens else None
        metadata = Metadata(
            request_id=request.request_id, provider=binding.provider,
            requested_model=binding.requested_model, resolved_model=info.get("model_name"),
            elapsed_ms=0, attempts=1, simulated=binding.simulated, usage=usage,
        )
    except (ValueError, AttributeError, TypeError):
        pass
    else:
        return parse_generation_response(
            message.content, request=request, output_type=output_type, metadata=metadata,
        )
    raise AIResponseError()
