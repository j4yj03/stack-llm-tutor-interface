import logging
import time
from typing import Any, Dict, List, Optional

from app import config
from app.llm._http import post_json
from app.llm.base import (
    LLMAuthError,
    LLMClient,
    LLMConnectionError,
    LLMResponseError,
    validate_messages
)


logger = logging.getLogger(__name__)


# Von der Referenz (docs/anthropic.api_messages.md) gepinnte API-Version.
ANTHROPIC_VERSION = "2023-06-01"

# Rollen, die in den top-level system-Parameter wandeln; alles andere
# als user/assistant ist in der Messages-API nicht vorgesehen.
SYSTEM_ROLES = {"system", "developer"}


class AnthropicMessagesClient(LLMClient):
    """
    Nativer Client für die Anthropic Messages API
    (POST {Basis-URL}/v1/messages).

    Die Messages-API (Referenz: docs/anthropic.api_messages.md) kennt
    keinen temperature-Parameter (Anthropic antwortete auf dem
    OpenAI-kompatiblen /v1/chat/completions-Shim mit "`temperature` is
    deprecated for this model") und kein chat_template_kwargs; der
    Systemprompt ist der top-level Parameter system. Ein JSON-Schema geht
    als output_config.format; reiner JSON-Modus ohne Schema bleibt
    Prompt-, Fence- und Aufruferprüfung. base_url/api_key sprechen den
    optionalen separaten Evaluation-Endpoint an; die Basis-URL darf mit
    oder ohne /v1 angegeben werden.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None
    ) -> None:
        base = (base_url or config.TUTOR_LLM_BASE_URL).rstrip("/")
        self.messages_url = (
            base
            + ("" if base.endswith("/v1") else "/v1")
            + "/messages"
        )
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
                "lokalen code/.env."
            )

        if json_schema is not None and not isinstance(json_schema, dict):
            raise ValueError(
                "json_schema muss ein JSON-Schema-Objekt sein"
            )

        system_parts: List[str] = []
        conversation: List[Dict[str, str]] = []
        for message in messages:
            role = str(message.get("role"))
            content = str(message.get("content"))
            if role in SYSTEM_ROLES:
                system_parts.append(content)
            elif role in ("user", "assistant"):
                conversation.append(
                    {"role": role, "content": content}
                )
            else:
                raise ValueError(
                    "Die Anthropic Messages API unterstützt nur die "
                    "Rollen system/developer/user/assistant: "
                    f"{role!r}"
                )

        if not conversation:
            raise ValueError(
                "Die Messages API benötigt mindestens eine "
                "user/assistant-Nachricht"
            )

        # temperature wird bewusst nie gesendet: die Messages-API der
        # Referenz hat keinen solchen Parameter; das angeforderte
        # Temperatur-Level bleibt Metadaten, das wirksame Verhalten ist
        # der Provider-Default und bleibt unbeobachtet.
        payload: Dict[str, Any] = {
            "model": model or config.TUTOR_LLM_MODEL,
            "max_tokens": max_tokens,
            "messages": conversation
        }

        if system_parts:
            payload["system"] = "\n\n".join(system_parts)

        if json_schema is not None:
            payload["output_config"] = {
                "format": {
                    "type": "json_schema",
                    "schema": json_schema
                }
            }

        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION
        }

        data = self._post_with_fallback(
            self.messages_url,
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
        (```json ... ```). Der Inhalt wird nicht repariert; die strikte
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
        """Ein Aufruf; lehnt der Anbieter output_config ab (z. B. ältere
        API-Versionen ohne structured outputs), entfällt das Feld im
        einzigen Wiederholungsversuch — die JSON-Pflicht bleibt dann
        Prompt- und Aufruferprüfung."""
        try:
            return post_json(
                url,
                payload,
                headers=headers,
                timeout=config.TUTOR_LLM_TIMEOUT
            )
        except LLMConnectionError as exc:
            if "output_config" not in payload or "output_config" not in str(exc):
                raise

            fallback = {
                key: value
                for key, value in payload.items()
                if key != "output_config"
            }

            logger.warning(
                "Anthropic-Aufruf fehlgeschlagen (%s); "
                "Wiederholung ohne output_config.",
                exc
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
        content_blocks = data.get("content")

        if not isinstance(content_blocks, list):
            raise LLMResponseError(
                "In der Anthropic-Antwort fehlt "
                "das Feld content"
            )

        texts = [
            block.get("text")
            for block in content_blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ]

        generated_text = "\n".join(
            text for text in texts if isinstance(text, str)
        ).strip()

        if not generated_text:
            stop_reason = data.get("stop_reason")

            raise LLMResponseError(
                "Anthropic lieferte eine leere Antwort "
                f"Modell={model} "
                f"stop_reason={stop_reason}"
            )

        return generated_text
