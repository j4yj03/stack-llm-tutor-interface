import logging
from typing import Any, Dict, List, Optional

from app import config
from app.llm._http import post_json
from app.llm.base import (
    LLMClient,
    LLMResponseError,
    validate_messages
)


logger = logging.getLogger(__name__)


class OllamaNativeClient(LLMClient):
    """
    Nativer Ollama-Client (POST /api/chat)
    als lokaler Entwicklungsfallback.

    TUTOR_LLM_BASE_URL muss dann den Ollama-Server
    ohne /v1 enthalten,
    z.B. http://127.0.0.1:11434.
    Über base_url kann der Client einen anderen
    Ollama-Server ansprechen; Standard ist die
    konfigurierte Tutor-Basis-URL.
    """

    def __init__(self, base_url: Optional[str] = None) -> None:
        self.base_url = (base_url or config.TUTOR_LLM_BASE_URL).rstrip("/")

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

        payload: Dict[str, Any] = {
            "model": model or config.TUTOR_LLM_MODEL,
            "messages": messages,
            "stream": False,
            "think": not config.TUTOR_LLM_DISABLE_THINKING,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens
            }
        }
        # Das Schema selbst bleibt ungenutzt; der native Fallback
        # erzwingt nur den JSON-Modus (format="json").
        if json_output or json_schema is not None:
            payload["format"] = "json"

        url = (
            f"{self.base_url.rstrip('/')}"
            "/api/chat"
        )

        data = post_json(
            url,
            payload,
            timeout=config.TUTOR_LLM_TIMEOUT
        )

        return self._extract_content(
            data,
            str(payload["model"])
        )

    @staticmethod
    def _extract_content(
        data: Dict[str, Any],
        model: str
    ) -> str:
        message = data.get("message")

        if not isinstance(message, dict):
            raise LLMResponseError(
                "In der Ollama-Antwort fehlt "
                "das Feld message"
            )

        generated_text = message.get("content")

        if (
            not isinstance(generated_text, str)
            or not generated_text.strip()
        ):
            raise LLMResponseError(
                "Ollama lieferte eine leere Chat-Antwort "
                f"Modell={model}"
            )

        return generated_text.strip()
