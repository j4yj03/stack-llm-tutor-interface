import math
import os
from pathlib import Path
from typing import Dict, List, Optional, Set


BASE_DIR = Path(__file__).resolve().parent.parent

_ENV_FILE = BASE_DIR / ".env"

try:
    from dotenv import load_dotenv
except ImportError:
    # Nicht-still wegpacken: Eine vorhandene, aber ignorierte .env fuehrt zu
    # irrefuehrenden Folgerroren (z. B. "Kein API-Key gesetzt"). Ohne .env
    # bleibt rein umgebungsvariablenbasierte Konfiguration ausdruecklich erlaubt.
    if _ENV_FILE.exists():
        raise RuntimeError(
            "python-dotenv ist nicht installiert, aber '"
            + str(_ENV_FILE)
            + "' existiert. Installiere python-dotenv "
            "(pip install python-dotenv) oder setze alle TUTOR_LLM_*, "
            "EVALUATION_LLM_* und TUTOR_*-Variablen "
            "direkt als Umgebungsvariablen."
        ) from None
else:
    load_dotenv(_ENV_FILE)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name, "1" if default else "0").strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} muss ein boolescher Wert sein (1/0, true/false)")


def _env_int(
    name: str,
    default: int,
    minimum: int,
    maximum: Optional[int] = None
) -> int:
    try:
        value = int(os.getenv(name, str(default)).strip())
    except ValueError as exc:
        raise RuntimeError(f"{name} muss eine Ganzzahl sein") from exc
    if value < minimum or (maximum is not None and value > maximum):
        raise RuntimeError(
            f"{name} muss mindestens {minimum}"
            + (f" und hoechstens {maximum}" if maximum is not None else "")
            + " sein"
        )
    return value


def _env_float(
    name: str,
    default: float,
    minimum: float,
    maximum: Optional[float] = None
) -> float:
    try:
        value = float(os.getenv(name, str(default)).strip())
    except ValueError as exc:
        raise RuntimeError(f"{name} muss eine endliche Zahl sein") from exc
    if (
        not math.isfinite(value)
        or value < minimum
        or (maximum is not None and value > maximum)
    ):
        raise RuntimeError(
            f"{name} muss endlich und mindestens {minimum}"
            + (f" und hoechstens {maximum}" if maximum is not None else "")
            + " sein"
        )
    return value


def _env_choice(name: str, default: str, choices: Set[str]) -> str:
    value = os.getenv(name, default).strip().lower()
    if value not in choices:
        raise RuntimeError(f"{name}: erlaubte Werte sind {sorted(choices)}")
    return value


TASK_DIR = BASE_DIR / "tasks"
SCHEMA_PATH = (
    BASE_DIR
    / "schemas"
    / "stack_ai_tutor_task.schema.json"
)
TEMPLATE_DIR = BASE_DIR / "app" / "templates"
_hint_levels_path = os.getenv("HINT_LEVELS_PATH", "config/hint_levels.json").strip()
if not _hint_levels_path:
    raise RuntimeError("HINT_LEVELS_PATH darf nicht leer sein")
HINT_LEVELS_PATH = Path(_hint_levels_path)
if not HINT_LEVELS_PATH.is_absolute():
    HINT_LEVELS_PATH = BASE_DIR / HINT_LEVELS_PATH

DATABASE_PATH = Path(
    os.getenv(
        "DATABASE_PATH",
        str(BASE_DIR / "data" / "tutor.db")
    )
)

# Tutor-LLM-Konfiguration (TUTOR_LLM_*; siehe AGENTS.md):
#   TUTOR_LLM_API_MODE: saia | ollama
#   TUTOR_LLM_BASE_URL: Basis-URL inkl. ggf. /v1
#   TUTOR_LLM_API_KEY:  nur lokal in code/.env setzen
TUTOR_LLM_API_MODE = os.getenv(
    "TUTOR_LLM_API_MODE",
    "saia"
).strip().lower()

TUTOR_LLM_BASE_URL = os.getenv(
    "TUTOR_LLM_BASE_URL",
    "https://chat-ai.academiccloud.de/v1"
).rstrip("/")

TUTOR_LLM_API_KEY = os.getenv(
    "TUTOR_LLM_API_KEY",
    ""
).strip()

TUTOR_LLM_MODEL = os.getenv(
    "TUTOR_LLM_MODEL",
    "qwen3.8-27b"
)

TUTOR_LLM_TIMEOUT = _env_int("TUTOR_LLM_TIMEOUT", 180, 1)
TUTOR_LLM_TEMPERATURE = _env_float("TUTOR_LLM_TEMPERATURE", 0.2, 0.0, 2.0)
TUTOR_LLM_MAX_TOKENS = _env_int("TUTOR_LLM_MAX_TOKENS", 400, 1, 32768)

# Wartezeit vor dem einen automatischen Wiederholungsversuch,
# wenn das Gateway einen Chat-Aufruf mit HTTP 5xx abweist.
TUTOR_LLM_RETRY_DELAY = _env_float("TUTOR_LLM_RETRY_DELAY", 2.0, 0.0)

# Reasoning/Thinking der Modelle unterdrücken
# (didaktische Hints, keine Token-Verschwendung).
# 1/true = aus (Standard), 0/false = zulassen.
TUTOR_LLM_DISABLE_THINKING = _env_bool("TUTOR_LLM_DISABLE_THINKING", True)

# Verifiziert am 15.09.2026 via GET /v1/models
DEFAULT_ALLOWED_MODELS: Set[str] = {
    "qwen3.8-27b",
    "qwen3.6-35b-a3b",
    "qwen3.5-122b-a10b",
    "gemma-4-31b-it",
    "openai-gpt-oss-120b",
    "mistral-medium-3.5-128b",
    "glm-4.7",
    "glm-5.3-flash",
    "meta-llama-3.1-8b-instruct",
    "claude-opus-5:latest",
    "claude-haiku-5-5"
}

ALLOWED_MODELS: Set[str] = {
    model.strip()
    for model in os.getenv(
        "TUTOR_LLM_ALLOWED_MODELS",
        ""
    ).split(",")
    if model.strip()
}

if not ALLOWED_MODELS:
    ALLOWED_MODELS = set(
        DEFAULT_ALLOWED_MODELS
    )

# Das Default-Modell bleibt immer auswählbar.
ALLOWED_MODELS.add(TUTOR_LLM_MODEL)


# Aktive Kontextoptionen der Tutor-Flows (Kommagetrennt in CONTEXT_OPTIONS).
# Gültig sind die ContextOptions-Felder, mit oder ohne Präfix "include_".
# Unbekannte Namen verhindern bewusst den Serverstart (Fail-fast).
#
# Auswertung der Flags:
# - Optionen schalten einzelne Abschnitte im User-Message-Kontext
#   (app/prompt_builder.py) ein; der Abschnittstext beschriftet je Flag,
#   was in den LLM-Kontext gelangt.
# - Loesungsschritte und Endloesung brauchen zusaetzlich die Stufenfreigabe
#   der aktiven HintPolicy (doppelte Freigabe, siehe _VALID → prompt_builder).
# - Auf Stufe 0 bzw. individueller Startwahl schneidet
#   TUTOR_STAGE0_CONTEXT_OPTIONS die angeforderten Flags unabhaengig zurück.
_VALID_CONTEXT_OPTIONS = frozenset({
    # Abfrage des vorangegangenen Codeblocks: Erlaubt die Ausweisung der
    # vervollstaendigten Aufgabenstellung im Prompt (Abschnitt AUFGABENSTELLUNG).
    "question_text",
    # Studierendeingabe; nicht vertrauenswuerdig, wird isoliert in
    # <student_answer> gerendert (nie ins System-Role).
    "student_answer",
    # Bereitgestellter Stack-Diagnosecode (Abschnitt PRT-DIAGNOSECODE bzw.
    # BEREITGESTELLTE DIAGNOSE).
    "diagnosis_code",
    # Bereitgestellter Feedbacktext des Pruefers, getrennt vom Code steuerbar.
    "prt_feedback",
    # Stack-Score; unabhaengig vom Diagnosemodus wahlbar; braucht einen echten Wert.
    "score",
    # Fachliche Lernziele der Aufgabe (Abschnitt LERNZIELE).
    "learning_goals",
    # Mathematische Regeln; lokales Task-JSON unterstuetzt das Feld bewusst nicht
    # (synchronisiertes Schema-Update noetig).
    "math_rules",
    # Referenzschritte; brauchen zusaetzlich die Stufenfreigabe (default Stufe 3).
    "solution_steps",
    # Referenzendloesung; doppelt gesperrt (Kontextflag UND Stufenfreigabe, Default Stufe 4).
    "final_answer",
    # Gerenderte Chat-Historie im Prompt; verbleibt serverseitig gespeichert.
    "chat_history",
})

_DEFAULT_CONTEXT_OPTIONS = (
    "question_text,student_answer,diagnosis_code,prt_feedback,"
    "learning_goals,solution_steps,final_answer,chat_history"
)


def _parse_context_options(
    raw: str,
    variable: str = "CONTEXT_OPTIONS"
) -> Dict[str, bool]:
    enabled: Dict[str, bool] = {
        name: False
        for name in _VALID_CONTEXT_OPTIONS
    }

    for name in raw.replace(";", ",").split(","):
        name = name.strip().lower().replace("-", "_")

        if not name:
            continue

        if name.startswith("include_"):
            name = name[len("include_"):]

        if name not in _VALID_CONTEXT_OPTIONS:
            raise RuntimeError(
                f"Unbekannte Kontextoption in {variable}: "
                f"'{name}'. Gueltige Werte: "
                f"{sorted(_VALID_CONTEXT_OPTIONS)}"
            )

        enabled[name] = True

    return enabled


CONTEXT_OPTIONS_ENABLED: Dict[str, bool] = _parse_context_options(
    os.getenv("CONTEXT_OPTIONS", _DEFAULT_CONTEXT_OPTIONS)
)

TUTOR_STAGE0_CONTEXT_OPTIONS: Dict[str, bool] = _parse_context_options(
    os.getenv(
        "TUTOR_STAGE0_CONTEXT_OPTIONS",
        "question_text,student_answer,learning_goals,math_rules,chat_history"
    ),
    "TUTOR_STAGE0_CONTEXT_OPTIONS"
)


# Debug-Ansicht der Tutor-Seite: 1 = Debug-Details (Hilfestufen-Dropdown,
# STACK-Diagnose, Prompt-/Options-Debugger) sichtbar (Entwicklung),
# 0 = für Studierende ausgeblendet.
DEBUG_MODE = _env_bool("DEBUG_MODE", True)

MAX_STUDENT_ANSWER_LENGTH = _env_int("MAX_STUDENT_ANSWER_LENGTH", 2000, 1)
MAX_QUESTION_TEXT_LENGTH = _env_int("MAX_QUESTION_TEXT_LENGTH", 5000, 1)

# Obergrenze des gespeicherten Aufgabentexts (JSON-API und Chat-Persistenz);
# kompatibel zum bisher festen Limit von 10000 Zeichen. Der aus Textbaustein
# und übertragener Funktion zusammengesetzte Text bleibt darunter.
MAX_CONTEXT_QUESTION_TEXT = max(
    10000,
    MAX_QUESTION_TEXT_LENGTH
)

MAX_CHAT_MESSAGE_LENGTH = _env_int("MAX_CHAT_MESSAGE_LENGTH", 2000, 1)
MAX_HISTORY_MESSAGES = _env_int("MAX_HISTORY_MESSAGES", 12, 1)

MIN_HINT_LEVEL = 0
MAX_HINT_LEVEL = _env_int("MAX_HINT_LEVEL", 4, MIN_HINT_LEVEL, 32)
DEFAULT_HINT_LEVEL = _env_int(
    "TUTOR_START_LEVEL", 1, MIN_HINT_LEVEL, MAX_HINT_LEVEL
)
TUTOR_START_MODE = _env_choice("TUTOR_START_MODE", "fixed", {"fixed", "individual"})
TUTOR_DIAGNOSIS_MODE = _env_choice(
    "TUTOR_DIAGNOSIS_MODE", "provided", {"provided", "model", "none"}
)
TUTOR_POLICY_MODE = _env_choice("TUTOR_POLICY_MODE", "tutor", {"tutor", "general"})
TUTOR_RESPONSE_FORMAT = _env_choice(
    "TUTOR_RESPONSE_FORMAT", "text", {"text", "structured"}
)
TUTOR_RULES_ID = os.getenv("TUTOR_RULES_ID", "default-policy").strip()
if not TUTOR_RULES_ID:
    raise RuntimeError("TUTOR_RULES_ID darf nicht leer sein")

TUTOR_ASK_ACTIVATING_QUESTION = _env_bool("TUTOR_ASK_ACTIVATING_QUESTION", True)
TUTOR_HIDE_HINT_LEVEL = _env_bool("TUTOR_HIDE_HINT_LEVEL", True)
TUTOR_ENFORCE_WORD_LIMIT = _env_bool("TUTOR_ENFORCE_WORD_LIMIT", True)

# LaTeX-Notationsregel im Tutormodus: 1 fordert LaTeX-Ausgabe mit \( \)/$$ $$
# (Anzeige der Formeln auf der Tutorseite via KaTeX); 0 entfernt diese Regel.
TUTOR_LATEX_NOTATION = _env_bool("TUTOR_LATEX_NOTATION", True)


def _reject_duplicate_keys(pairs: List[tuple]) -> Dict:
    result: Dict = {}
    for key, value in pairs:
        if key in result:
            raise RuntimeError(f"TUTOR_EXTRA_RULES: doppelter Schluessel {key!r}")
        result[key] = value
    return result


def _parse_extra_rules(raw: str, max_level: int) -> Dict[str, List[str]]:
    """Parst TUTOR_EXTRA_RULES: {"all": [...], "0": [...], ...}.

    Literale Textdaten (kein Template). Fail-fast bei jeder Verletzung. Ergebnis
    mit kanonischer Schluesselreihenfolge ("all" zuerst, Stufen aufsteigend).
    """
    import json
    import unicodedata

    text = raw.strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"TUTOR_EXTRA_RULES ist kein gueltiges JSON: {exc}") from None
    if not isinstance(parsed, dict):
        raise RuntimeError("TUTOR_EXTRA_RULES muss ein JSON-Objekt sein")

    def level_key(key: str) -> bool:
        return key == "all" or (
            key.isascii() and key.isdigit() and str(int(key)) == key
            and MIN_HINT_LEVEL <= int(key) <= max_level
        )

    unknown = sorted(key for key in parsed if not level_key(key))
    if unknown:
        raise RuntimeError(
            f"TUTOR_EXTRA_RULES: unbekannte Schluessel {unknown}; erlaubt sind "
            f"'all' und aktive Stufen {MIN_HINT_LEVEL}..{max_level}"
        )

    result: Dict[str, List[str]] = {}
    for key in sorted(parsed, key=lambda k: (k != "all", 0 if k == "all" else int(k))):
        rules = parsed[key]
        if not isinstance(rules, list) or not 1 <= len(rules) <= 8:
            raise RuntimeError(
                f"TUTOR_EXTRA_RULES[{key!r}]: Liste mit 1 bis 8 Regeln erwartet"
            )
        cleaned: List[str] = []
        for rule in rules:
            if not isinstance(rule, str):
                raise RuntimeError(f"TUTOR_EXTRA_RULES[{key!r}]: nur Strings erlaubt")
            stripped = rule.strip()
            if not 1 <= len(stripped) <= 300:
                raise RuntimeError(
                    f"TUTOR_EXTRA_RULES[{key!r}]: Regel muss 1 bis 300 Zeichen lang sein"
                )
            if any(unicodedata.category(ch).startswith("C") for ch in stripped):
                raise RuntimeError(
                    f"TUTOR_EXTRA_RULES[{key!r}]: Steuerzeichen oder Zeilenumbrueche "
                    "sind nicht erlaubt"
                )
            if stripped in cleaned:
                raise RuntimeError(f"TUTOR_EXTRA_RULES[{key!r}]: doppelte Regel")
            cleaned.append(stripped)
        result[key] = cleaned
    return result


# Zusatzregeln (B0/F3): stufenbezogen oder "all", nur im Tutormodus eingebaut.
TUTOR_EXTRA_RULES: Dict[str, List[str]] = _parse_extra_rules(
    os.getenv("TUTOR_EXTRA_RULES", ""), MAX_HINT_LEVEL
)

TUTOR_ADAPTIVE_ENABLED = _env_bool("TUTOR_ADAPTIVE_ENABLED", False)
TUTOR_ADAPTIVE_AFTER_SECONDS = _env_float("TUTOR_ADAPTIVE_AFTER_SECONDS", 120.0, 0.0)
TUTOR_ADAPTIVE_STEP = _env_int("TUTOR_ADAPTIVE_STEP", 1, 1)
TUTOR_ADAPTIVE_MAX_LEVEL = _env_int(
    "TUTOR_ADAPTIVE_MAX_LEVEL", MAX_HINT_LEVEL, MIN_HINT_LEVEL, MAX_HINT_LEVEL
)
TUTOR_ADAPTIVE_CONFUSION_PHRASES: List[str] = list(dict.fromkeys(
    phrase.strip().lower()
    for phrase in os.getenv(
        "TUTOR_ADAPTIVE_CONFUSION_PHRASES",
        "ich verstehe nicht,keine ahnung,ich weiss nicht,no idea"
    ).replace(";", ",").split(",")
    if phrase.strip()
))

EVALUATION_API_ENABLED = _env_bool("EVALUATION_API_ENABLED", False)
EVALUATION_JUDGE_LLM = os.getenv("EVALUATION_JUDGE_LLM", "").strip()

# Optionale separate API fuer die Evaluation (Kostenverteilung):
# leer bedeutet, dass der Judge denselben Endpoint wie der Tutor
# (TUTOR_LLM_BASE_URL) und denselben Key (TUTOR_LLM_API_KEY) nutzt.
# Basis-Endpoint, Key und API-Modus koennen abweichen; die
# Modellallowlist bleibt gemeinsam konfiguriert.
EVALUATION_LLM_BASE_URL = os.getenv("EVALUATION_LLM_BASE_URL", "").strip().rstrip("/")
EVALUATION_LLM_API_KEY = os.getenv("EVALUATION_LLM_API_KEY", "").strip()
# Leer = TUTOR_LLM_API_MODE. Erlaubt z. B. Tutor auf saia (OpenAI-
# kompatibel) und Judge nativ auf anthropic (POST /v1/messages).
EVALUATION_LLM_API_MODE = os.getenv("EVALUATION_LLM_API_MODE", "").strip().lower()

# Geschütztes Auth-Secret der Evaluation-API: dasselbe Credential, das der
# Judge tatsächlich nutzt (EVALUATION_LLM_API_KEY, sonst TUTOR_LLM_API_KEY).
# Kein separates EVALUATION_API_TOKEN; der Header X-Evaluation-Token bleibt.
# Provider-Keys niemals loggen, committen oder in Snapshots/URLs ausgeben.
EVALUATION_API_SECRET = EVALUATION_LLM_API_KEY or TUTOR_LLM_API_KEY
if EVALUATION_API_ENABLED and not EVALUATION_API_SECRET:
    raise RuntimeError(
        "EVALUATION_LLM_API_KEY (oder TUTOR_LLM_API_KEY) ist bei "
        "EVALUATION_API_ENABLED=1 erforderlich"
    )
EVALUATION_JUDGE_TEMPERATURE = _env_float("EVALUATION_JUDGE_TEMPERATURE", 0.0, 0.0, 2.0)
EVALUATION_JUDGE_MAX_TOKENS = _env_int("EVALUATION_JUDGE_MAX_TOKENS", 1200, 1, 32768)
