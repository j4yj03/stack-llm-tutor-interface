from typing import Optional

from app import config
from app.llm.anthropic import AnthropicMessagesClient
from app.llm.base import LLMClient, LLMError
from app.llm.ollama import OllamaNativeClient
from app.llm.saia import SAIClient


# litellm/openai sind Aliase für den
# OpenAI-kompatiblen SAIClient.
SAIA_MODE_ALIASES = {"saia", "litellm", "openai"}

OLLAMA_MODE_ALIASES = {"ollama"}

# Nativer Anthropic-Modus: POST /v1/messages statt des
# OpenAI-kompatiblen /v1/chat/completions-Shims.
ANTHROPIC_MODE_ALIASES = {"anthropic", "anthropic_messages"}

ALL_MODE_ALIASES = SAIA_MODE_ALIASES | OLLAMA_MODE_ALIASES | ANTHROPIC_MODE_ALIASES


def create_llm_client(
    mode: Optional[str] = None,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None
) -> LLMClient:
    """
    Wählt das LLM-Backend nach TUTOR_LLM_API_MODE
    (oder explizitem mode).

    base_url/api_key überschreiben die konfigurierten Werte
    (leer/None = konfigurierte Tutor-Standardwerte); der Judge
    nutzt dies für den optionalen separaten Evaluation-Endpoint
    (EVALUATION_LLM_BASE_URL / EVALUATION_LLM_API_KEY).
    """

    selected = (
        mode
        or config.TUTOR_LLM_API_MODE
    )

    if isinstance(selected, str):
        selected = selected.strip().lower()

    if selected in SAIA_MODE_ALIASES:
        return SAIClient(base_url=base_url, api_key=api_key)

    if selected in OLLAMA_MODE_ALIASES:
        return OllamaNativeClient(base_url=base_url)

    if selected in ANTHROPIC_MODE_ALIASES:
        return AnthropicMessagesClient(base_url=base_url, api_key=api_key)

    raise LLMError(
        "Unbekannter TUTOR_LLM_API_MODE: "
        f"{selected!r}. "
        "Erlaubt: saia, ollama, anthropic"
    )
