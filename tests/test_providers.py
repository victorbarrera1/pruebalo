import json
import sys
from types import SimpleNamespace

import httpx
import pytest

from pruebalo import providers
from pruebalo.providers import ProviderError


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for var in (
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "PRUEBALO_MODEL",
        "OLLAMA_HOST",
    ):
        monkeypatch.delenv(var, raising=False)


def test_ollama_sends_json_chat_request():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"content": '{"findings": []}'}})

    p = providers.OllamaProvider(host="localhost:11434", client=client(handler))
    assert p.complete("sys", "user") == '{"findings": []}'
    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["body"]["model"] == providers.DEFAULT_OLLAMA_MODEL
    assert seen["body"]["format"] == "json"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "sys"}


def test_ollama_friendly_errors():
    def down(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(ProviderError, match="ollama serve"):
        providers.OllamaProvider(client=client(down)).complete("s", "u")

    missing = client(lambda r: httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(ProviderError, match="ollama pull"):
        providers.OllamaProvider(model="tiny", client=missing).complete("s", "u")

    broken = client(lambda r: httpx.Response(500, text="boom"))
    with pytest.raises(ProviderError, match="500"):
        providers.OllamaProvider(client=broken).complete("s", "u")


def test_openai_compatible_uses_base_url_and_key(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://localhost:1234/v1/")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"choices": [{"message": {"content": "[]"}}]})

    p = providers.OpenAICompatibleProvider(model="local-model", client=client(handler))
    assert p.complete("s", "u") == "[]"
    assert seen == {"url": "http://localhost:1234/v1/chat/completions", "auth": "Bearer sk-test"}


def test_openai_requires_a_model():
    with pytest.raises(ProviderError, match="--model"):
        providers.OpenAICompatibleProvider()


def test_anthropic_with_fake_client():
    calls = {}

    def create(**kwargs):
        calls.update(kwargs)
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text='{"findings": []}')],
        )

    fake = SimpleNamespace(messages=SimpleNamespace(create=create))
    p = providers.AnthropicProvider(model="some-claude-model", client=fake)
    assert p.complete("sys", "user") == '{"findings": []}'
    assert calls["model"] == "some-claude-model"
    assert calls["system"] == "sys"


def test_anthropic_refusal_and_missing_sdk(monkeypatch):
    refusal = SimpleNamespace(
        messages=SimpleNamespace(create=lambda **k: SimpleNamespace(stop_reason="refusal"))
    )
    with pytest.raises(ProviderError, match="declined"):
        providers.AnthropicProvider(model="m", client=refusal).complete("s", "u")
    monkeypatch.setitem(sys.modules, "anthropic", None)
    with pytest.raises(ProviderError, match="pruebalo\\[anthropic\\]"):
        providers.AnthropicProvider(model="m")


def test_detect_and_get_provider(monkeypatch):
    assert providers.detect() == "ollama"
    assert isinstance(providers.get_provider(), providers.OllamaProvider)
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    assert providers.detect() == "openai"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert providers.detect() == "anthropic"
    monkeypatch.setenv("PRUEBALO_MODEL", "custom")
    assert providers.get_provider("ollama").model == "custom"
    with pytest.raises(ProviderError, match="Unknown provider"):
        providers.get_provider("gemini")
