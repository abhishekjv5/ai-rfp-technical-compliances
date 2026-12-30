"""Validate untrusted model content separately from adapter-owned metadata."""

import json
import math
from typing import NoReturn

from backend.ai.contracts import GenerationRequest, GenerationResult, Metadata, Output
from backend.core.exceptions import AIResponseError

MAX_RESPONSE_BYTES = 1_048_576


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key.")
    return result


def _invalid_number(_: str) -> NoReturn:
    raise ValueError("Non-finite JSON number.")


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        _invalid_number(token)
    return value


def parse_generation_response(
    content: str | bytes,
    *,
    request: GenerationRequest,
    output_type: type[Output],
    metadata: Metadata,
) -> GenerationResult[Output]:
    """Parse a single grounded answer. The caller selects the trusted task schema.

    Handle provider refusals or incomplete generations before calling this function.
    Matching citations establish provenance, not the correctness of a conclusion.
    """
    if not isinstance(content, (str, bytes)) or not 0 < len(content) <= MAX_RESPONSE_BYTES:
        raise AIResponseError()
    try:
        raw = content.encode("utf-8") if isinstance(content, str) else content
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("Response exceeds the byte limit.")
        # Pydantic alone accepts repeated keys. Check every object before schema
        # validation, then use JSON mode for strict tuples and other wire types.
        payload = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_object,
            parse_constant=_invalid_number, parse_float=_finite_float,
        )
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object.")
        output = output_type.model_validate_json(raw, strict=True, extra="forbid")
        result = GenerationResult[output_type](metadata=metadata, output=output)
        return result.validate_for(request)
    except (ValueError, RecursionError):
        # Raise outside the handler so exceptions carrying source data are not chained.
        pass
    raise AIResponseError()
