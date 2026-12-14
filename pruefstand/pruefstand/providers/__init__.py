"""Provider-Registry: baut Adapter aus der Konfiguration."""

from __future__ import annotations

from typing import Any

from ..models import Property
from .base import Provider
from .http_llm import AnthropicProvider, OpenAICompatProvider, WebhookProvider
from .mock import MockProvider

__all__ = ["Provider", "MockProvider", "AnthropicProvider", "OpenAICompatProvider",
           "WebhookProvider", "build_provider"]


def build_provider(cfg: dict[str, Any], profiles: list[Property]) -> Provider:
    kind = cfg.get("kind", "mock")
    name = cfg.get("name", kind)
    if kind == "mock":
        return MockProvider(
            name=name, profiles=profiles,
            error_rate=float(cfg.get("error_rate", 0.3)),
            refusal_rate=float(cfg.get("refusal_rate", 0.1)),
            seed=int(cfg.get("seed", 0)), model=cfg.get("model", "mock-1"),
        )
    if kind == "anthropic":
        return AnthropicProvider(name=name, model=cfg.get("model", "claude-sonnet-5-5"),
                                 api_key_env=cfg.get("api_key_env", "ANTHROPIC_API_KEY"))
    if kind == "openai_compat":
        return OpenAICompatProvider(
            name=name, model=cfg["model"],
            base_url=cfg.get("base_url", "https://api.openai.com/v1"),
            api_key_env=cfg.get("api_key_env", "OPENAI_API_KEY"))
    if kind == "webhook":
        return WebhookProvider(name=name, url=cfg["url"],
                               token_env=cfg.get("token_env"),
                               model=cfg.get("model", "webhook"))
    raise ValueError(f"unbekannter Provider-Typ: {kind}")
