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
from app.llm.saia import SAIClient


MESSAGES = [
    {"role": "system", "content": "Du bist ein Tutor."},
    {"role": "user", "content": "Gib einen Hinweis."}
]

SAIA_URL = (
    config.TUTOR_LLM_BASE_URL.rstrip("/")
    + "/chat/completions"
)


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
    """Liefert die angegebene Antwort; bei einer Liste wird sie als
    Reihenfolge aufeinanderfolgender POST-Antworten zurückgegeben."""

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
def saia_key(monkeypatch):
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


def _client_response():
    return FakeResponse(
        json_data={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "  Hinweis: Kettenregel.  "
                    },
                    "finish_reason": "stop"
                }
            ]
        }
    )


def test_saia_happy_path(
    monkeypatch,
    saia_key
):
    session = FakeSession(_client_response())
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    answer = SAIClient().chat(
        messages=MESSAGES,
        model="qwen3-32b",
        temperature=0.1,
        max_tokens=99
    )

    assert answer == "Hinweis: Kettenregel."

    call = session.calls[0]

    assert call["url"] == SAIA_URL
    assert call["verify"] is True
    assert call["headers"][
        "Authorization"
    ] == "Bearer test-key-123"
    assert call["json"]["model"] == "qwen3-32b"
    assert call["json"]["messages"] == MESSAGES
    assert call["json"]["stream"] is False
    assert call["json"]["temperature"] == 0.1
    assert call["json"]["max_tokens"] == 99
    assert call["json"]["chat_template_kwargs"] == {
        "enable_thinking": False
    }


def test_saia_thinking_allowed_via_config(
    monkeypatch,
    saia_key
):
    monkeypatch.setattr(
        config,
        "TUTOR_LLM_DISABLE_THINKING",
        False
    )
    session = FakeSession(_client_response())
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    SAIClient().chat(messages=MESSAGES)

    assert (
        "chat_template_kwargs"
        not in session.calls[0]["json"]
    )


def test_saia_missing_key_raises_auth(
    monkeypatch
):
    monkeypatch.setattr(
        config,
        "TUTOR_LLM_API_KEY",
        ""
    )

    with pytest.raises(LLMAuthError):
        SAIClient().chat(messages=MESSAGES)


def test_saia_http_401_maps_to_auth_error(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        FakeResponse(
            status_code=401,
            json_data={"error": "unauthorized"},
            text="unauthorized"
        )
    )
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    with pytest.raises(LLMAuthError):
        SAIClient().chat(messages=MESSAGES)


def test_saia_http_429_maps_to_rate_limit(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        FakeResponse(
            status_code=429,
            json_data={"error": "rate limited"},
            text="rate limited",
            headers={"Retry-After": "36"}
        )
    )
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    with pytest.raises(LLMRateLimitError) as excinfo:
        SAIClient().chat(messages=MESSAGES)

    assert "Retry-After=36" in str(excinfo.value)


def test_saia_http_500_maps_to_connection_error(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        FakeResponse(
            status_code=500,
            json_data={"error": "boom"},
            text="boom"
        )
    )
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    with pytest.raises(LLMConnectionError):
        SAIClient().chat(messages=MESSAGES)

    # Ein Fallback-Versuch ohne das vLLM-spezifische Feld, dann Abbruch.
    assert len(session.calls) == 2
    assert "chat_template_kwargs" in session.calls[0]["json"]
    assert "chat_template_kwargs" not in session.calls[1]["json"]


def test_saia_retries_successfully_without_thinking_flag(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        [
            FakeResponse(status_code=500, text=""),
            _client_response()
        ]
    )
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    answer = SAIClient().chat(messages=MESSAGES)

    assert answer == "Hinweis: Kettenregel."
    assert len(session.calls) == 2
    assert "chat_template_kwargs" not in session.calls[1]["json"]


def _json_response(content):
    return FakeResponse(
        json_data={
            "choices": [
                {
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop"
                }
            ]
        }
    )


ANTHROPIC_RESPONSE_FORMAT_ERROR = (
    '{"error":{"code":"invalid_request_error","message":'
    '"response_format.type: Input should be \'json_schema\'",'
    '"type":"invalid_request_error","param":null}}'
)


@pytest.mark.parametrize("thinking_disabled", [True, False])
def test_saia_retries_without_rejected_response_format(
    monkeypatch,
    saia_key,
    thinking_disabled
):
    monkeypatch.setattr(
        config, "TUTOR_LLM_DISABLE_THINKING", thinking_disabled
    )
    session = FakeSession(
        [
            FakeResponse(
                status_code=400,
                text=ANTHROPIC_RESPONSE_FORMAT_ERROR
            ),
            _json_response('```json\n{"bewertung": 4}\n```')
        ]
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    answer = SAIClient().chat(messages=MESSAGES, json_output=True)

    assert answer == '{"bewertung": 4}'
    assert len(session.calls) == 2
    assert session.calls[0]["json"]["response_format"] == {
        "type": "json_object"
    }
    assert "response_format" not in session.calls[1]["json"]
    assert "chat_template_kwargs" not in session.calls[1]["json"]


def test_saia_keeps_response_format_for_unrelated_errors(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        [
            FakeResponse(status_code=500, text=""),
            _json_response('{"hint": "x"}')
        ]
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    assert SAIClient().chat(
        messages=MESSAGES, json_output=True
    ) == '{"hint": "x"}'
    assert session.calls[1]["json"]["response_format"] == {
        "type": "json_object"
    }


ANTHROPIC_TEMPERATURE_ERROR = (
    '{"error":{"code":"invalid_request_error","message":'
    '"`temperature` is deprecated for this model.",'
    '"type":"invalid_request_error","param":null}}'
)


def test_saia_retries_without_rejected_temperature(
    monkeypatch,
    saia_key
):
    """Anthropic lehnt temperature fuer manche Modelle ab; der eine
    Fallback-Versuch entfaellt dann ohne das Feld (Provider-Default)."""
    session = FakeSession(
        [
            FakeResponse(
                status_code=400,
                text=ANTHROPIC_TEMPERATURE_ERROR
            ),
            _json_response('{"bewertung": 4}')
        ]
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    answer = SAIClient().chat(
        messages=MESSAGES,
        temperature=0.0,
        json_output=True
    )

    assert answer == '{"bewertung": 4}'
    assert len(session.calls) == 2
    assert session.calls[0]["json"]["temperature"] == 0.0
    assert "temperature" not in session.calls[1]["json"]
    assert "response_format" in session.calls[1]["json"]


def test_saia_retries_drops_every_named_rejected_field(
    monkeypatch,
    saia_key
):
    """Nennt der Fehler mehrere abgelehnte Felder, entfallen alle im
    selben einen Wiederholungsversuch."""
    combined_error = (
        '{"error":{"code":"invalid_request_error","message":'
        '"temperature is deprecated; response_format.type: '
        'Input should be \'json_schema\'",'
        '"type":"invalid_request_error","param":null}}'
    )
    session = FakeSession(
        [
            FakeResponse(status_code=400, text=combined_error),
            _json_response('{"bewertung": 2}')
        ]
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    assert SAIClient().chat(
        messages=MESSAGES,
        temperature=0.0,
        json_output=True
    ) == '{"bewertung": 2}'
    assert len(session.calls) == 2
    assert "temperature" not in session.calls[1]["json"]
    assert "response_format" not in session.calls[1]["json"]


def test_saia_keeps_temperature_for_unrelated_errors(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        [
            FakeResponse(status_code=500, text=""),
            _client_response()
        ]
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    SAIClient().chat(messages=MESSAGES, temperature=0.3)

    assert session.calls[1]["json"]["temperature"] == 0.3


_JUDGE_SCHEMA = {
    "type": "object",
    "title": "ManualJudgement",
    "properties": {
        "bewertung": {"type": "integer"},
        "begruendung": {"type": "string"}
    },
    "required": ["bewertung", "begruendung"],
    "additionalProperties": False
}


def test_saia_json_schema_sends_strict_envelope(
    monkeypatch,
    saia_key
):
    session = FakeSession(_json_response('{"bewertung": 3}'))
    monkeypatch.setattr(http_module, "SESSION", session)

    answer = SAIClient().chat(
        messages=MESSAGES, json_output=True, json_schema=_JUDGE_SCHEMA
    )

    assert answer == '{"bewertung": 3}'
    assert session.calls[0]["json"]["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "ManualJudgement",
            "strict": True,
            "schema": _JUDGE_SCHEMA
        }
    }


def test_saia_json_schema_without_json_output_is_json_mode(
    monkeypatch,
    saia_key
):
    session = FakeSession(_json_response('{"bewertung": 2}'))
    monkeypatch.setattr(http_module, "SESSION", session)

    assert SAIClient().chat(
        messages=MESSAGES, json_schema=_JUDGE_SCHEMA
    ) == '{"bewertung": 2}'
    assert "response_format" in session.calls[0]["json"]


def test_saia_json_schema_retry_drops_rejected_response_format(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        [
            FakeResponse(
                status_code=400,
                text=ANTHROPIC_RESPONSE_FORMAT_ERROR
            ),
            _json_response('```json\n{"bewertung": 5}\n```')
        ]
    )
    monkeypatch.setattr(http_module, "SESSION", session)

    answer = SAIClient().chat(
        messages=MESSAGES, json_schema=_JUDGE_SCHEMA
    )

    assert answer == '{"bewertung": 5}'
    assert len(session.calls) == 2
    assert "response_format" not in session.calls[1]["json"]


def test_saia_json_schema_must_be_a_dict(
    monkeypatch,
    saia_key
):
    with pytest.raises(ValueError, match="JSON-Schema"):
        SAIClient().chat(messages=MESSAGES, json_schema=["not-a-dict"])  # type: ignore[arg-type]


def test_saia_json_schema_falls_back_to_plain_json_without_title(
    monkeypatch,
    saia_key
):
    session = FakeSession(_json_response('{"a": 1}'))
    monkeypatch.setattr(http_module, "SESSION", session)

    schema = {"type": "object", "properties": {}, "additionalProperties": False}
    SAIClient().chat(messages=MESSAGES, json_schema=schema)

    envelope = session.calls[0]["json"]["response_format"]
    assert envelope["json_schema"]["name"] == "response"
    assert envelope["json_schema"]["strict"] is True


@pytest.mark.parametrize("content,expected", [
    ('```json\n{"a": 1}\n```', '{"a": 1}'),
    ('```\n{"a": 1}\n```', '{"a": 1}'),
    ('{"a": 1}', '{"a": 1}'),
    ('```python\n{"a": 1}\n```', '```python\n{"a": 1}\n```'),
    ('Text ```json\n{"a": 1}\n```', 'Text ```json\n{"a": 1}\n```'),
])
def test_saia_strips_single_json_fence_only_in_json_mode(
    monkeypatch,
    saia_key,
    content,
    expected
):
    session = FakeSession(_json_response(content))
    monkeypatch.setattr(http_module, "SESSION", session)

    assert SAIClient().chat(messages=MESSAGES, json_output=True) == expected
    assert SAIClient().chat(messages=MESSAGES) == content


def test_saia_no_retry_when_thinking_allowed(
    monkeypatch,
    saia_key
):
    monkeypatch.setattr(
        config,
        "TUTOR_LLM_DISABLE_THINKING",
        False
    )
    session = FakeSession(
        FakeResponse(status_code=500, text="")
    )
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    with pytest.raises(LLMConnectionError):
        SAIClient().chat(messages=MESSAGES)

    assert len(session.calls) == 1


def test_saia_empty_content_raises_response_error(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        FakeResponse(
            json_data={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "   "
                        },
                        "finish_reason": "length"
                    }
                ]
            }
        )
    )
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    with pytest.raises(LLMResponseError):
        SAIClient().chat(messages=MESSAGES)


def test_saia_missing_choices_raises_response_error(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        FakeResponse(json_data={})
    )
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    with pytest.raises(LLMResponseError):
        SAIClient().chat(messages=MESSAGES)


def test_saia_invalid_json_raises_response_error(
    monkeypatch,
    saia_key
):
    session = FakeSession(
        FakeResponse(text="<html>oops</html>")
    )
    monkeypatch.setattr(
        http_module,
        "SESSION",
        session
    )

    with pytest.raises(LLMResponseError):
        SAIClient().chat(messages=MESSAGES)


def test_saia_connection_error_mapping(
    monkeypatch,
    saia_key
):
    class BrokenSession:
        def post(self, url, **kwargs):
            raise requests.exceptions.ConnectionError(
                "refused"
            )

    monkeypatch.setattr(
        http_module,
        "SESSION",
        BrokenSession()
    )

    with pytest.raises(LLMConnectionError):
        SAIClient().chat(messages=MESSAGES)


def test_saia_timeout_mapping(
    monkeypatch,
    saia_key
):
    class SlowSession:
        def post(self, url, **kwargs):
            raise requests.exceptions.Timeout()

    monkeypatch.setattr(
        http_module,
        "SESSION",
        SlowSession()
    )

    with pytest.raises(LLMConnectionError):
        SAIClient().chat(messages=MESSAGES)
