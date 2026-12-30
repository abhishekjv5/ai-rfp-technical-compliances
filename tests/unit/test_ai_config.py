import os

import pytest
from pydantic import ValidationError

from backend.ai.config import AISettings, Approval, EmbeddingRoute, Route, load_ai_settings
from backend.core.exceptions import AIProviderError

pytestmark = pytest.mark.unit
ROUTE = Route(provider="fixture", model="m1", endpoint="https://ai.example.org/v1")
KEY = "synthetic-only"
APPROVED = frozenset({Approval(capability="generation", route=ROUTE)})


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for name in list(os.environ):
        if name.upper().startswith("AI_"):
            monkeypatch.delenv(name)
    monkeypatch.setitem(AISettings.model_config, "env_file", None)


def test_default_denies_even_with_credentials(monkeypatch):
    monkeypatch.setenv("AI_GENERATION_KEY", KEY)
    monkeypatch.setenv("AI_GENERATION", ROUTE.model_dump_json())
    settings = load_ai_settings()
    assert not settings.enabled
    with pytest.raises(AIProviderError):
        settings.resolve("generation", approvals=APPROVED, project_authorized=True)


@pytest.mark.parametrize("capability", ["generation", "vision", "embeddings"])
def test_environment_selection_and_redaction(capability, monkeypatch):
    route = ROUTE
    if capability == "embeddings":
        route = EmbeddingRoute(**ROUTE.model_dump(), profile="fixture-m1")
    prefix = "AI_" + capability.upper()
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv(prefix, route.model_dump_json())
    monkeypatch.setenv(prefix + "_KEY", KEY)
    settings = load_ai_settings()
    approval = Approval(capability=capability, route=route)
    resolved = settings.resolve(capability, approvals=frozenset({approval}), project_authorized=True)
    assert resolved.api_key.get_secret_value() == KEY
    assert resolved.route == route
    for obj in (resolved, settings):
        assert KEY not in repr(obj)
        assert KEY not in obj.model_dump_json()
        assert not any(k.endswith("key") for k in obj.model_dump())


@pytest.mark.parametrize("key", [None, "", "   "])
def test_key_required(key):
    settings = AISettings(enabled=True, generation=ROUTE, generation_key=key)
    with pytest.raises(AIProviderError):
        settings.resolve("generation", approvals=APPROVED, project_authorized=True)


def test_authorization_independent_of_settings():
    settings = AISettings(enabled=True, generation=ROUTE, generation_key=KEY,
                          vision=ROUTE, vision_key=KEY)
    with pytest.raises(AIProviderError):
        settings.resolve("generation", approvals=APPROVED)
    with pytest.raises(AIProviderError):
        settings.resolve("generation", project_authorized=True)
    for capability in ("vision", "embeddings", "unknown"):
        with pytest.raises(AIProviderError):
            settings.resolve(capability, approvals=APPROVED, project_authorized=True)


@pytest.mark.parametrize("change", [
    {"model": "m2"}, {"provider": "other"}, {"endpoint": "https://ai.example.org/v2"},
    {"endpoint": "https://ai.example.org.other.example/v1"},
])
def test_exact_approval(change):
    route = Route(**(ROUTE.model_dump() | change))
    settings = AISettings(enabled=True, generation=route, generation_key=KEY)
    with pytest.raises(AIProviderError):
        settings.resolve("generation", approvals=APPROVED, project_authorized=True)


@pytest.mark.parametrize("endpoint", [
    "http://ai.example.org", "https://user@ai.example.org", "https://ai.example.org:123",
    "https://ai.example.org?key=value", "https://ai.example.org/#fragment",
    "https://ai.example.org/../other", "https://127.0.0.1", "file:///tmp/example",
])
def test_invalid_destination(endpoint):
    with pytest.raises(ValidationError):
        Route(provider="test", model="m", endpoint=endpoint)


def test_profile_constraints():
    with pytest.raises(ValidationError):
        EmbeddingRoute(**ROUTE.model_dump(), profile="test", dimensions=768)
    with pytest.raises(ValidationError):
        EmbeddingRoute(**ROUTE.model_dump())


@pytest.mark.parametrize("bad", [KEY, '{"provider":"synthetic-only"}'])
def test_invalid_configuration_safe(monkeypatch, bad):
    monkeypatch.setenv("AI_GENERATION", bad)
    with pytest.raises(AIProviderError) as error:
        load_ai_settings()
    assert KEY not in str(error.value)
