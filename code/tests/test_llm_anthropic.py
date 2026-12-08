import pytest
import requests

import app.config as config
import app.llm._http as http_module
from app.llm import (
    LLMAuthError,
    LLMConnectionError,
    LLMRateLimitError,
    LLMResponseError
)
from app.llm.anthropic import ANTHROPIC_VERSION, AnthropicMessagesClient


MESSAGES = [
    {"role": "system", "content": "Du bist ein Tutor."},
    {"role": "user", "content": "Gib einen Hinweis."}
]

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


class FakeResponse:
    def __init__(
        self,
        status_code=200,
        json_data=None,
        text="",
        headers=None
    ):
        self.status_code = status_code
        self._json = json_data
        self.text = text
        self.headers = headers or {}

    def json(self):
        if self._json is None:
            raise ValueError("Keine JSON-Daten")

        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(
                f"HTTP {self.status_code}",
                response=self
            )


class FakeSession:
    def __init__(self, response):
        self.responses = (
            list(response) if isinstance(response, list) else [response]
        )
        self.calls = []

    def post(self, url, json=None, headers=None, timeout=None, verify=None):
        self.calls.append(
            {
                "url": url,
                "json": json,
                "headers": headers,
                "timeout": timeout,
                "verify": verify
            }
        )

        if len(self.responses) > 1:
            return self.responses.pop(0)

        return self.responses[0]


@pytest.fixture
def anthropic_key(monkeypatch):
    monkeypatch.setattr(
        config,
        "TUTOR_LLM_API_KEY",
        "test-key-123"
    )
    monkeypatch.setattr(
        config,
        "TUTOR_LLM_RETRY_DELAY",
        0
    )


def _message_response(text="Hinweis: Kettenregel."):
    return FakeResponse(
        json_data={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-test",
            "content": [{"type": "text", "text": text}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 10, "output_tokens": 5}
        }
    )


def test_anthropic_happy_path_sends_messages_api_envelope(
    monkeypatch,
    anthropic_key
):
    session = FakeSession(_message_response())
    monkeypatch.setattr(http_module, "SESSION", session)

    client = AnthropicMessagesClient(
        base_url="https://api.anthropic.com/v1",
        api_key="anthropic-key"
    )
    answer = client.chat(
        messages=MESSAGES,
        model="claude-haiku-5-5",
        temperature=0.0,
        max_tokens=99
    )

    assert answer == "Hinweis: Kettenregel."

    call = session.calls[0]

    assert call["url"] == ANTHROPIC_URL
    assert call["verify"] is True
    assert call["headers"]["x-api-key"] == "anthropic-key"
    assert call["headers"]["anthropic-version"] == ANTHROPIC_VERSION
    assert call["headers"]["Content-Type"] == "application/json"
    # Keine Authorization-Bearer-Header des OpenAI-Shims.
    assert "Authorization" not in call["headers"]

    payload = call["json"]
    assert payload["model"] == "claude-haiku-5-5"
    assert payload["max_tokens"] == 99
    # Die Messages-API hat keinen temperature-Parameter; er wird
    # bewusst nie gesendet (Provider-Default, nicht beobachtbar).
    assert "temperature" not in payload
    assert "chat_template_kwargs" not in payload
    assert "response_format" not in payload
    # Systemrolle wird zum top-level system-Parameter.
    assert payload["system"] == "Du bist ein Tutor."
    assert payload["messages"] == [
        {"role": "user", "content": "Gib einen Hinweis."}
    ]


def test_anthropic_base_url_without_v1_suffix(monkeypatch, anthropic_key):
    session = FakeSession(_message_response())
    monkeypatch.setattr(http_module, "SESSION", session)

    client = AnthropicMessagesClient(
        base_url="https://api.anthropic.com",
        api_key="anthropic-key"
    )
    client.chat(messages=MESSAGES)

    assert session.calls[0]["url"] == ANTHROPIC_URL


def test_anthropic_missing_key_raises_auth(monkeypatch):
    monkeypatch.setattr(config, "TUTOR_LLM_API_KEY", "")

    with pytest.raises(LLMAuthError):
        AnthropicMessagesClient().chat(messages=MESSAGES)


def test_anthropic_http_401_maps_to_auth_error(
    monkeypatch,
    anthropic_key
):
    session = FakeSession(
        FakeResponse(
            status_code=401,
            json_data={"error": "unauthorized"},
            text="unauthorized"
        )
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    with pytest.raises(LLMAuthError):
        AnthropicMessagesClient().chat(messages=MESSAGES)

    assert len(session.calls) == 1


def test_anthropic_http_429_maps_to_rate_limit(
    monkeypatch,
    anthropic_key
):
    session = FakeSession(
        FakeResponse(
            status_code=429,
            json_data={"error": "rate limited"},
            text="rate limited",
            headers={"Retry-After": "12"}
        )
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    with pytest.raises(LLMRateLimitError) as excinfo:
        AnthropicMessagesClient().chat(messages=MESSAGES)

    assert "Retry-After=12" in str(excinfo.value)


def test_anthropic_http_500_maps_to_connection_error(
    monkeypatch,
    anthropic_key
):
    session = FakeSession(
        FakeResponse(status_code=500, json_data={"error": "boom"}, text="boom")
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    with pytest.raises(LLMConnectionError):
        AnthropicMessagesClient().chat(messages=MESSAGES)

    # Es gibt kein abgelehntes Feld; ein zweiter Versuch findet nicht statt.
    assert len(session.calls) == 1


def test_anthropic_empty_content_raises_response_error(
    monkeypatch,
    anthropic_key
):
    session = FakeSession(
        FakeResponse(
            json_data={
                "type": "message",
                "content": [],
                "stop_reason": "max_tokens"
            }
        )
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    with pytest.raises(LLMResponseError) as excinfo:
        AnthropicMessagesClient().chat(messages=MESSAGES)

    assert "max_tokens" in str(excinfo.value)


def test_anthropic_ignores_non_text_blocks(monkeypatch, anthropic_key):
    session = FakeSession(
        FakeResponse(
            json_data={
                "type": "message",
                "content": [
                    {"type": "thinking", "thinking": "geheim"},
                    {"type": "text", "text": '{"bewertung": 4}'}
                ],
                "stop_reason": "end_turn"
            }
        )
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    answer = AnthropicMessagesClient().chat(
        messages=MESSAGES, json_output=True
    )

    assert answer == '{"bewertung": 4}'


_SCHEMA = {
    "type": "object",
    "title": "ManualJudgement",
    "properties": {
        "bewertung": {"type": "integer"},
        "begruendung": {"type": "string"}
    },
    "required": ["bewertung", "begruendung"],
    "additionalProperties": False
}


def test_anthropic_json_schema_uses_output_config(monkeypatch, anthropic_key):
    session = FakeSession(_message_response('{"bewertung": 3}'))
    monkeypatch.setattr(http_module, "SESSION", session)

    answer = AnthropicMessagesClient().chat(
        messages=MESSAGES, json_schema=_SCHEMA
    )

    assert answer == '{"bewertung": 3}'
    assert session.calls[0]["json"]["output_config"] == {
        "format": {"type": "json_schema", "schema": _SCHEMA}
    }


def test_anthropic_plain_json_output_has_no_output_config(
    monkeypatch,
    anthropic_key
):
    session = FakeSession(_message_response('```json\n{"a": 1}\n```'))
    monkeypatch.setattr(http_module, "SESSION", session)

    answer = AnthropicMessagesClient().chat(messages=MESSAGES, json_output=True)

    assert answer == '{"a": 1}'
    assert "output_config" not in session.calls[0]["json"]


def test_anthropic_retries_without_rejected_output_config(
    monkeypatch,
    anthropic_key
):
    session = FakeSession(
        [
            FakeResponse(
                status_code=400,
                text='{"error":{"message":"output_config: unsupported"}}'
            ),
            _message_response('{"bewertung": 5}')
        ]
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    answer = AnthropicMessagesClient().chat(
        messages=MESSAGES, json_schema=_SCHEMA
    )

    assert answer == '{"bewertung": 5}'
    assert len(session.calls) == 2
    assert "output_config" not in session.calls[1]["json"]


def test_anthropic_no_retry_when_error_does_not_name_output_config(
    monkeypatch,
    anthropic_key
):
    """Ohne genannten Feldnamen gibt es nichts zu verwerfen; der Aufruf
    scheitert ohne Wiederholungsversuch."""
    session = FakeSession(FakeResponse(status_code=500, text=""))
    monkeypatch.setattr(http_module, "SESSION", session)

    with pytest.raises(LLMConnectionError):
        AnthropicMessagesClient().chat(messages=MESSAGES, json_schema=_SCHEMA)

    assert len(session.calls) == 1
    assert "output_config" in session.calls[0]["json"]


def test_anthropic_rejects_tool_role(anthropic_key):
    with pytest.raises(ValueError, match="Rollen"):
        AnthropicMessagesClient().chat(
            messages=[{"role": "tool", "content": "x"}]
        )


def test_anthropic_rejects_conversation_without_user_or_assistant(
    anthropic_key
):
    with pytest.raises(ValueError, match="user/assistant"):
        AnthropicMessagesClient().chat(
            messages=[{"role": "system", "content": "nur system"}]
        )
