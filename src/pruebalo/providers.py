"""Language model backends. Local first: Ollama needs no key and sends no code anywhere."""

from __future__ import annotations

import os
from typing import Protocol

import httpx

DEFAULT_OLLAMA_MODEL = "qwen2.5-coder:7b"
TIMEOUT = httpx.Timeout(600.0, connect=10.0)


class ProviderError(RuntimeError):
    pass


class Provider(Protocol):
    name: str
    model: str

    def complete(self, system: str, user: str) -> str: ...


class OllamaProvider:
    """A model served by Ollama on this machine (or wherever OLLAMA_HOST points)."""

    name = "ollama"

    def __init__(self, model: str | None = None, host: str | None = None, client=None):
        self.model = model or DEFAULT_OLLAMA_MODEL
        self.host = (host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
        if not self.host.startswith("http"):
            self.host = f"http://{self.host}"
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def complete(self, system: str, user: str) -> str:
        body = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        try:
            resp = self.client.post(f"{self.host}/api/chat", json=body)
        except httpx.ConnectError as exc:
            raise ProviderError(
                f"Could not reach Ollama at {self.host}. Start it with `ollama serve` "
                f"and pull a model with `ollama pull {self.model}`."
            ) from exc
        if resp.status_code == 404:
            raise ProviderError(
                f"Ollama has no model '{self.model}'. Pull it with `ollama pull {self.model}`."
            )
        _raise_for_status(resp, "Ollama")
        return resp.json()["message"]["content"]


class OpenAICompatibleProvider:
    """Any server with an OpenAI-style /chat/completions endpoint.

    Works with OpenAI itself and with OpenRouter, Groq, Together, LM Studio,
    llama.cpp's server or vLLM by setting ``OPENAI_BASE_URL``.
    """

    name = "openai"

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        client=None,
    ):
        self.model = model or os.environ.get("PRUEBALO_MODEL") or ""
        if not self.model:
            raise ProviderError(
                "The openai provider needs a model: pass --model or PRUEBALO_MODEL."
            )
        self.base_url = (
            base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        ).rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def complete(self, system: str, user: str) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        try:
            resp = self.client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
        except httpx.ConnectError as exc:
            raise ProviderError(f"Could not reach {self.base_url}.") from exc
        _raise_for_status(resp, self.base_url)
        return resp.json()["choices"][0]["message"]["content"] or ""


class AnthropicProvider:
    """Claude models through the official Anthropic SDK (``pip install 'pruebalo[anthropic]'``)."""

    name = "anthropic"

    def __init__(self, model: str | None = None, client=None):
        self.model = model or os.environ.get("PRUEBALO_MODEL") or ""
        if not self.model:
            raise ProviderError(
                "The anthropic provider needs a model: pass --model or PRUEBALO_MODEL."
            )
        if client is None:
            try:
                import anthropic
            except ImportError as exc:
                raise ProviderError(
                    "The anthropic provider needs the SDK: pip install 'pruebalo[anthropic]'."
                ) from exc
            client = anthropic.Anthropic()
        self.client = client

    def complete(self, system: str, user: str) -> str:
        message = self.client.messages.create(
            model=self.model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        if getattr(message, "stop_reason", None) == "refusal":
            raise ProviderError("The model declined to review this change.")
        return "".join(
            block.text for block in message.content if getattr(block, "type", "") == "text"
        )


PROVIDERS = {
    "ollama": OllamaProvider,
    "openai": OpenAICompatibleProvider,
    "anthropic": AnthropicProvider,
}


def detect() -> str:
    """Provider to use when none is given: a configured key wins, else local Ollama."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENAI_BASE_URL"):
        return "openai"
    return "ollama"


def get_provider(name: str = "auto", model: str | None = None) -> Provider:
    name = (name or "auto").lower()
    if name == "auto":
        name = detect()
    try:
        cls = PROVIDERS[name]
    except KeyError:
        options = ", ".join(sorted(PROVIDERS))
        raise ProviderError(f"Unknown provider '{name}'. Use one of: {options}.") from None
    return cls(model=model or os.environ.get("PRUEBALO_MODEL") or None)


def _raise_for_status(resp: httpx.Response, who: str) -> None:
    if resp.is_success:
        return
    detail = resp.text.strip().replace("\n", " ")[:300]
    raise ProviderError(f"{who} answered {resp.status_code}: {detail}")
