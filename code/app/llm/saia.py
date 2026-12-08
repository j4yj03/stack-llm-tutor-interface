import logging
import time
from typing import Any, Dict, List, Optional

from app import config
from app.llm._http import post_json
from app.llm.base import (
    LLMConnectionError,
    LLMAuthError,
    LLMClient,
    LLMResponseError,
    validate_messages
)


logger = logging.getLogger(__name__)


class SAIClient(LLMClient):
    """
    OpenAI-kompatibler Client für die GWDG
    SAIA-Plattform (Scalable AI Accelerator).

    Ruft POST {TUTOR_LLM_BASE_URL}/chat/completions auf.
    TUTOR_LLM_BASE_URL enthält die API-Version,
    z.B. https://chat-ai.academiccloud.de/v1.
    Über base_url/api_key kann der Client einen anderen
    Endpoint (z. B. den Evaluation-Endpoint des Judges)
    ansprechen; Standard sind die konfigurierten Tutor-Werte.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None
    ) -> None:
        self.base_url = (base_url or config.TUTOR_LLM_BASE_URL).rstrip("/")
        self.api_key = (
            api_key if api_key else config.TUTOR_LLM_API_KEY
        )

    def chat(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: int = 400,
        json_output: bool = False,
        json_schema: Optional[dict] = None
    ) -> str:
        validate_messages(messages)

        api_key = self.api_key

        if not api_key:
            raise LLMAuthError(
                "Kein API-Key gesetzt: TUTOR_LLM_API_KEY "
                "(bzw. EVALUATION_LLM_API_KEY) fehlt in der "
                "lokalen code/.env. "
                "Eigene Keys gibt es unter "
                "https://saia.gwdg.de/dashboard"
            )

        if json_schema is not None and not isinstance(json_schema, dict):
            raise ValueError(
                "json_schema muss ein JSON-Schema-Objekt sein"
            )

        payload: Dict[str, Any] = {
            "model": model or config.TUTOR_LLM_MODEL,
            "messages": messages,
            "stream": False,
            "temperature": temperature,
            "max_tokens": max_tokens
        }

        # Anthropic-OpenAI-Kompatibilitaet akzeptiert nur json_schema
        # mit strict:true; JSON-Schema-Limits (z. B. keine
        # minimum/maximum/minLength/maxLength, additionalProperties:false
        # auf jedem Objekt) erfuellt das uebergebene Schema.
        if json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": str(json_schema.get("title") or "response"),
                    "strict": True,
                    "schema": json_schema
                }
            }
        elif json_output:
            payload["response_format"] = {
                "type": "json_object"
            }

        # vLLM-typische Option: Reasoning unterdrücken,
        # damit das Token-Budget dem Hinweis zugutekommt.
        if config.TUTOR_LLM_DISABLE_THINKING:
            payload["chat_template_kwargs"] = {
                "enable_thinking": False
            }

        url = (
            f"{self.base_url.rstrip('/')}"
            "/chat/completions"
        )

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}"
        }

        data = self._post_with_fallback(
            url,
            payload,
            headers
        )

        content = self._extract_content(
            data,
            str(payload["model"])
        )

        if json_output or json_schema is not None:
            content = self._strip_json_fence(content)

        return content

    @staticmethod
    def _strip_json_fence(content: str) -> str:
        """Entfernt genau einen umschließenden Markdown-Codeblock
        (```json ... ```), den manche Anbieter ohne JSON-Modus
        ausgeben. Der Inhalt wird nicht repariert; die strikte
        JSON-Validierung bleibt beim Aufrufer."""
        if not (content.startswith("```") and content.endswith("```")):
            return content

        inner = content[3:-3]
        first_newline = inner.find("\n")

        if first_newline == -1:
            return content

        language = inner[:first_newline].strip().lower()

        if language not in ("", "json"):
            return content

        return inner[first_newline + 1:].strip()

    @classmethod
    def _post_with_fallback(
        cls,
        url: str,
        payload: Dict[str, Any],
        headers: Dict[str, str]
    ) -> Dict[str, Any]:
        """Ein Aufruf; schlägt er mit HTTP-Fehler oder Netzwerkfehlern
        fehl, wird einmalig ohne das vLLM-spezifische Feld wiederholt,
        sofern vorhanden. Manche Gateways beantworten chat_template_kwargs
        mit HTTP 500 und leerem Body (siehe AGENTS.md, Known Issue 8).
        Lehnt der Anbieter ein optionales Feld ab (z. B. response_format
        auf Anthropics OpenAI-kompatiblem Endpoint oder temperature für
        ein Modell ohne Temperature-Steuerung), entfällt im selben einen
        Wiederholungsversuch auch dieses Feld; die JSON-Pflicht bleibt
        dann Prompt- und Aufruferprüfung, die Generation nutzt den
        Provider-Default des verworfenen Parameters."""
        try:
            return post_json(
                url,
                payload,
                headers=headers,
                timeout=config.TUTOR_LLM_TIMEOUT
            )
        except LLMConnectionError as exc:
            dropped = {"chat_template_kwargs"}

            for optional in ("response_format", "temperature"):
                if optional in payload and optional in str(exc):
                    dropped.add(optional)

            fallback = {
                key: value
                for key, value in payload.items()
                if key not in dropped
            }

            if fallback == payload:
                raise

            logger.warning(
                "SAIA-Aufruf fehlgeschlagen (%s); "
                "Wiederholung ohne %s.",
                exc,
                ", ".join(
                    sorted(key for key in dropped if key in payload)
                )
            )
            time.sleep(config.TUTOR_LLM_RETRY_DELAY)

            return post_json(
                url,
                fallback,
                headers=headers,
                timeout=config.TUTOR_LLM_TIMEOUT
            )

    @staticmethod
    def _extract_content(
        data: Dict[str, Any],
        model: str
    ) -> str:
        choices = data.get("choices")

        if (
            not isinstance(choices, list)
            or not choices
        ):
            raise LLMResponseError(
                "In der SAIA-Antwort fehlt "
                "das Feld choices"
            )

        first_choice = choices[0]

        if not isinstance(first_choice, dict):
            raise LLMResponseError(
                "Der erste SAIA-Choice ist ungültig"
            )

        message = first_choice.get("message")

        if not isinstance(message, dict):
            raise LLMResponseError(
                "In der SAIA-Antwort fehlt "
                "choices[0].message"
            )

        generated_text = message.get("content")

        if (
            not isinstance(generated_text, str)
            or not generated_text.strip()
        ):
            finish_reason = first_choice.get(
                "finish_reason"
            )

            raise LLMResponseError(
                "SAIA lieferte eine leere Chat-Antwort "
                f"Modell={model} "
                f"finish_reason={finish_reason}"
            )

        return generated_text.strip()
