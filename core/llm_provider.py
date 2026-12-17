"""Where Claude requests are sent: Anthropic's own API (the default) or Google Vertex AI's European Union endpoint.

MODEL_PROVIDER=vertex-eu sends every model call to Vertex's "eu" multi-region, which Google routes only to regions inside
the EU. The address is fixed here: it is not a setting, and ANTHROPIC_VERTEX_BASE_URL does not change it, so a stray
variable cannot move requests out of the EU. A provider name that is not known is an error, never a quiet fall back to
Anthropic's API.

This covers model requests only. Web search, connectors, email and cloud sync go where they are configured to go.
See docs/EU_PROCESSING.md.
"""
from __future__ import annotations

ANTHROPIC = "anthropic"
VERTEX_EU = "vertex-eu"
VERTEX_EU_URL = "https://aiplatform.eu.rep.googleapis.com/v1"

# Google's multi-region endpoints cost 10 percent more than the global list price (Claude 4.5 and later).
VERTEX_EU_PRICE_FACTOR = 1.1


def _settings():
    from core.config import get_settings
    return get_settings()


def provider() -> str:
    value = (_settings().MODEL_PROVIDER or "").strip().lower() or ANTHROPIC
    if value not in (ANTHROPIC, VERTEX_EU):
        raise ValueError(f"MODEL_PROVIDER={value!r} is not known. Use {ANTHROPIC!r} or {VERTEX_EU!r}, or leave it blank.")
    return value


def missing_setting() -> str:
    """The setting the chosen provider needs and does not have, or "" when it has what it needs."""
    settings = _settings()
    if provider() == VERTEX_EU:
        return "" if settings.VERTEX_PROJECT_ID.strip() else "VERTEX_PROJECT_ID"
    return "" if settings.ANTHROPIC_API_KEY else "ANTHROPIC_API_KEY"


def price_factor() -> float:
    """What to multiply Anthropic's list price by for the chosen provider."""
    try:
        return VERTEX_EU_PRICE_FACTOR if provider() == VERTEX_EU else 1.0
    except Exception:
        return 1.0


def make_client():
    import anthropic
    settings = _settings()
    if provider() == VERTEX_EU:
        missing = missing_setting()
        if missing:
            raise RuntimeError(f"{missing} is not set: MODEL_PROVIDER={VERTEX_EU} needs it")
        return anthropic.AnthropicVertex(project_id=settings.VERTEX_PROJECT_ID.strip(), region="eu", base_url=VERTEX_EU_URL)
    return anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
