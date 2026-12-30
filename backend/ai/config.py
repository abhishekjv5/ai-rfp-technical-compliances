"""Lazy AI configuration. Only trusted application code supplies route approvals."""

import re
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError

from backend.ai.contracts import Contract, EMBEDDING_DIMENSIONS, Identifier
from backend.core.config import BASE_DIR
from backend.core.exceptions import AIProviderError

Capability = Literal["generation", "vision", "embeddings"]


class Route(Contract):
    provider: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,99}$")
    model: Identifier
    endpoint: str = Field(max_length=512)

    @field_validator("endpoint")
    @classmethod
    def check_endpoint(cls, value: str) -> str:
        # Exact HTTPS destinations only. No credentials, ports, query or fragments.
        if not re.fullmatch(
            r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
            r"(?:/[A-Za-z0-9_-]+)*/?", value
        ):
            raise ValueError("Expected a canonical HTTPS endpoint.")
        return value


class EmbeddingRoute(Route):
    profile: Identifier
    dimensions: Literal[1536] = EMBEDDING_DIMENSIONS


class Approval(Contract):
    capability: Capability
    route: EmbeddingRoute | Route


class ResolvedRoute(Contract):
    capability: Capability
    route: EmbeddingRoute | Route
    api_key: SecretStr = Field(exclude=True, repr=False)


class AISettings(BaseSettings):
    """Load on demand. An absent route is disabled independently of the master switch."""

    model_config = SettingsConfigDict(
        env_prefix="AI_", env_file=BASE_DIR / ".env", env_file_encoding="utf-8",
        extra="ignore", frozen=True, hide_input_in_errors=True,
    )

    enabled: bool = False
    generation: Route | None = None
    vision: Route | None = None
    embeddings: EmbeddingRoute | None = None
    generation_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    vision_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    embeddings_key: SecretStr | None = Field(default=None, exclude=True, repr=False)

    def resolve(
        self, capability: Capability, *,
        approvals: frozenset[Approval] = frozenset(),
        project_authorized: bool = False,
    ) -> ResolvedRoute:
        if not self.enabled or project_authorized is not True:
            raise AIProviderError()
        routes = {
            "generation": (self.generation, self.generation_key),
            "vision": (self.vision, self.vision_key),
            "embeddings": (self.embeddings, self.embeddings_key),
        }
        route, key = routes.get(capability, (None, None))
        if route is None or Approval(capability=capability, route=route) not in approvals:
            raise AIProviderError()
        if key is None or not key.get_secret_value().strip():
            raise AIProviderError()
        return ResolvedRoute(capability=capability, route=route, api_key=key)


def load_ai_settings() -> AISettings:
    """Expose a safe application error for invalid environment or dotenv input."""
    try:
        return AISettings()
    except (ValueError, SettingsError):
        raise AIProviderError("AI configuration is invalid.") from None
