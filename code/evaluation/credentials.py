"""Clientseitiges Credential fuer geschuetzte Evaluation-Routen.

Das Auth-Secret ist dasselbe Credential, das der Server-Judge
tatsaechlich nutzt: EVALUATION_LLM_API_KEY, sonst TUTOR_LLM_API_KEY
(gleicher Fallback wie die Judge-Backend-Auswahl). Der Wert bleibt auf
die Prozessumgebung beschraenkt (Notebooks laden ihn beim Start aus
code/.env); nie in URLs, Snapshots, Manifeste oder Logs.
"""

import os
from typing import List


CREDENTIAL_ENV_NAMES = ("EVALUATION_LLM_API_KEY", "TUTOR_LLM_API_KEY")


def evaluation_credentials() -> List[str]:
    """Nichtleere Credentialkandidaten in Fallback-Reihenfolge (Leak-Pruefung)."""
    values: List[str] = []
    for name in CREDENTIAL_ENV_NAMES:
        value = os.getenv(name, "").strip()
        if value:
            values.append(value)
    return values


def evaluation_credential() -> str:
    """Aktives Auth-Secret fuer X-Evaluation-Token; leer ohne Konfiguration."""
    values = evaluation_credentials()
    return values[0] if values else ""
