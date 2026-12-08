import pytest

import app.config as config
from app.llm import (
    AnthropicMessagesClient,
    LLMError,
    OllamaNativeClient,
    SAIClient,
    create_llm_client
)
from app.ollama_client import (
    OllamaClientError,
    call_ollama_chat
)


class FakeLLMClient:
    def __init__(self):
        self.calls = []

    def chat(
        self,
        messages,
        model=None,
        temperature=0.2,
        max_tokens=400,
        json_output=False
    ):
        self.calls.append(
            {
                "messages": messages,
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "json_output": json_output
            }
        )
        return "Fiktiver Hinweis"


def test_factory_selects_saia():
    client = create_llm_client("saia")

    assert isinstance(client, SAIClient)


def test_factory_selects_ollama():
    client = create_llm_client("ollama")

    assert isinstance(client, OllamaNativeClient)


def test_factory_litellm_alias_maps_to_saia():
    client = create_llm_client("litellm")

    assert isinstance(client, SAIClient)


def test_factory_selects_anthropic_messages_client():
    client = create_llm_client("anthropic")

    assert isinstance(client, AnthropicMessagesClient)


def test_factory_anthropic_alias_variants():
    assert isinstance(
        create_llm_client("Anthropic_Messages"),
        AnthropicMessagesClient
    )


def test_factory_uses_configured_mode(
    monkeypatch
):
    monkeypatch.setattr(
        config,
        "TUTOR_LLM_API_MODE",
        "ollama"
    )

    assert isinstance(
        create_llm_client(),
        OllamaNativeClient
    )


def test_factory_rejects_unknown_mode():
    with pytest.raises(LLMError):
        create_llm_client("huggingface")


def test_factory_passes_endpoint_overrides(monkeypatch):
    """Basis-URL/Key-Overrides erreichen den Client (Evaluation-Endpoint)."""
    client = create_llm_client(
        "saia",
        base_url="https://evaluation.example/v1/",
        api_key="evaluation-key",
    )
    assert isinstance(client, SAIClient)
    assert client.base_url == "https://evaluation.example/v1"
    assert client.api_key == "evaluation-key"

    ollama = create_llm_client("ollama", base_url="http://127.0.0.1:11500")
    assert isinstance(ollama, OllamaNativeClient)
    assert ollama.base_url == "http://127.0.0.1:11500"

    anthropic = create_llm_client(
        "anthropic",
        base_url="https://api.anthropic.com",
        api_key="anthropic-key",
    )
    assert isinstance(anthropic, AnthropicMessagesClient)
    assert anthropic.messages_url == "https://api.anthropic.com/v1/messages"
    assert anthropic.api_key == "anthropic-key"

    # Ohne Override gelten die konfigurierten Tutor-Werte.
    default = create_llm_client("saia")
    assert default.base_url == config.TUTOR_LLM_BASE_URL.rstrip("/")
    assert default.api_key == config.TUTOR_LLM_API_KEY


def test_compat_wrapper_delegates(
    monkeypatch
):
    fake = FakeLLMClient()

    monkeypatch.setattr(
        "app.ollama_client.create_llm_client",
        lambda: fake
    )

    answer = call_ollama_chat(
        messages=[
            {"role": "user", "content": "Test"}
        ],
        model="qwen3-32b",
        temperature=0.1,
        max_tokens=50
    )

    assert answer == "Fiktiver Hinweis"
    assert fake.calls[0]["model"] == "qwen3-32b"
    assert fake.calls[0]["temperature"] == 0.1
    assert fake.calls[0]["max_tokens"] == 50


def test_compat_wrapper_error_alias():
    assert OllamaClientError is LLMError
