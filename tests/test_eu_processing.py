"""MODEL_PROVIDER=vertex-eu sends model requests to Google's EU endpoint and nowhere else. No network: requests are captured."""
import json

import httpx
import pytest

from core import llm_provider, models
from core.config import get_settings


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "MODEL_PROVIDER", "")
    monkeypatch.setattr(s, "VERTEX_PROJECT_ID", "")
    monkeypatch.setattr(s, "ANTHROPIC_API_KEY", "sk-ant-fake")
    for name in ("CLAUDE_PRICE_IN_PER_MTOK", "CLAUDE_PRICE_OUT_PER_MTOK"):
        monkeypatch.delenv(name, raising=False)
    return s


def eu(settings, project="my-project"):
    settings.MODEL_PROVIDER, settings.VERTEX_PROJECT_ID = "vertex-eu", project
    return settings


def test_off_by_default_uses_anthropics_api(settings):
    assert llm_provider.provider() == "anthropic"
    assert llm_provider.price_factor() == 1.0
    client = llm_provider.make_client()
    assert type(client).__name__ == "Anthropic"
    assert client.base_url.host == "api.anthropic.com"


def test_a_request_goes_to_the_eu_endpoint_even_if_the_sdk_variable_says_otherwise(settings, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_VERTEX_BASE_URL", "https://elsewhere.example/v1")
    eu(settings)
    client = llm_provider.make_client()
    seen = []

    def answer(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
                                         "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
                                         "usage": {"input_tokens": 1, "output_tokens": 1}})

    client.access_token = "test-token"   # stands in for Google's sign-in
    client._client = httpx.Client(transport=httpx.MockTransport(answer))
    reply = client.messages.create(model="claude-sonnet-5-5", max_tokens=5, messages=[{"role": "user", "content": "hi"}])

    assert reply.content[0].text == "ok"
    assert str(seen[0].url) == ("https://aiplatform.eu.rep.googleapis.com/v1/projects/my-project/locations/eu"
                                "/publishers/anthropic/models/claude-sonnet-5-5:rawPredict")
    assert "x-api-key" not in seen[0].headers
    assert "model" not in json.loads(seen[0].content)


def test_the_shared_client_is_the_eu_one(settings, monkeypatch):
    from agents import executor
    eu(settings)
    monkeypatch.setattr(executor, "_client", None)
    assert type(executor._get_client()).__name__ == "AnthropicVertex"


def test_missing_project_stops_instead_of_using_anthropic(settings):
    eu(settings, project=" ")
    assert llm_provider.missing_setting() == "VERTEX_PROJECT_ID"
    with pytest.raises(RuntimeError, match="VERTEX_PROJECT_ID"):
        llm_provider.make_client()


@pytest.mark.parametrize("typo", ["vertex_eu", "vertex", "bedrock"])
def test_a_provider_that_is_not_known_is_an_error(settings, typo):
    settings.MODEL_PROVIDER = typo
    with pytest.raises(ValueError, match="MODEL_PROVIDER"):
        llm_provider.make_client()


def test_eu_needs_no_anthropic_key(settings):
    settings.ANTHROPIC_API_KEY = ""
    assert llm_provider.missing_setting() == "ANTHROPIC_API_KEY"
    eu(settings)
    assert llm_provider.missing_setting() == ""


def test_prices_include_the_eu_premium(settings):
    base = models.price_per_mtok("claude-opus-5-5")
    eu(settings)
    assert models.price_per_mtok("claude-opus-5-5") == pytest.approx((base[0] * 1.1, base[1] * 1.1))
