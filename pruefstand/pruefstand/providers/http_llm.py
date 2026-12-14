"""Adapter fuer echte Assistenten und Agenten ueber HTTP.

Nur Standardbibliothek, damit der MVP ohne Installation laeuft.
API-Schluessel kommen aus Umgebungsvariablen, nie aus der Konfiguration.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .base import SYSTEM_PROMPT, Provider

_TIMEOUT = 90


def _post(url: str, payload: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:400]
        raise RuntimeError(f"HTTP {exc.code}: {body}") from None


class AnthropicProvider(Provider):
    """Claude ueber die Messages API."""

    def __init__(self, name: str = "claude", model: str = "claude-sonnet-5-5",
                 max_tokens: int = 700, api_key_env: str = "ANTHROPIC_API_KEY"):
        self.name, self.model, self.max_tokens = name, model, max_tokens
        self._key_env = api_key_env

    def ask(self, question: str) -> str:
        key = os.environ.get(self._key_env)
        if not key:
            raise RuntimeError(f"{self._key_env} nicht gesetzt")
        data = _post(
            "https://api.anthropic.com/v1/messages",
            {"model": self.model, "max_tokens": self.max_tokens,
             "system": SYSTEM_PROMPT,
             "messages": [{"role": "user", "content": question}]},
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
        )
        return "".join(b.get("text", "") for b in data.get("content", []))


class OpenAICompatProvider(Provider):
    """Jeder Endpunkt mit /chat/completions (OpenAI, Perplexity, lokale Modelle)."""

    def __init__(self, name: str, model: str,
                 base_url: str = "https://api.openai.com/v1",
                 api_key_env: str = "OPENAI_API_KEY", max_tokens: int = 700):
        self.name, self.model = name, model
        self.base_url = base_url.rstrip("/")
        self._key_env = api_key_env
        self.max_tokens = max_tokens

    def ask(self, question: str) -> str:
        key = os.environ.get(self._key_env)
        if not key:
            raise RuntimeError(f"{self._key_env} nicht gesetzt")
        data = _post(
            f"{self.base_url}/chat/completions",
            {"model": self.model, "max_tokens": self.max_tokens,
             "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                          {"role": "user", "content": question}]},
            {"Authorization": f"Bearer {key}"},
        )
        return data["choices"][0]["message"].get("content") or ""


class WebhookProvider(Provider):
    """Destinations-Chatbot oder Booking-Agent hinter einem eigenen Endpunkt.

    Erwartet POST {"question": "..."} und eine Antwort mit einem Textfeld
    (answer, reply, text oder message).
    """

    def __init__(self, name: str, url: str, token_env: str | None = None,
                 model: str = "webhook"):
        self.name, self.url, self.model = name, url, model
        self._token_env = token_env

    def ask(self, question: str) -> str:
        headers = {}
        if self._token_env:
            tok = os.environ.get(self._token_env)
            if not tok:
                raise RuntimeError(f"{self._token_env} nicht gesetzt")
            headers["Authorization"] = f"Bearer {tok}"
        data = _post(self.url, {"question": question}, headers)
        for k in ("answer", "reply", "text", "message", "output"):
            if isinstance(data.get(k), str):
                return data[k]
        return json.dumps(data, ensure_ascii=False)
