"""Zentrale Tutor-Konfiguration: validierte JSON-Defaults und Umgebung."""

import json
import math
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Set


BASE_DIR = Path(__file__).resolve().parent.parent

# Typ und Erklaerung der nicht-geheimen JSON-Defaults. Credentials, URLs und
# Datenbankpfade bleiben ausschliesslich in .env bzw. der Prozessumgebung.
SETTINGS = {
    "TUTOR_PROMT_REVISION": ("text", "Aktive Promptrevision; muss in promts/prompts.json existieren."),
    "TUTOR_LLM_API_MODE": ("text", "Backend fuer Tutoraufrufe, z. B. saia oder ollama."),
    "TUTOR_LLM_MODEL": ("text", "Default-Modellalias; wird auch zur Allowlist hinzugefuegt."),
    "TUTOR_LLM_ALLOWED_MODELS": ("csv", "Kommagetrennte erlaubte Modellaliase; leer nutzt die eingebaute Liste."),
    "TUTOR_LLM_TIMEOUT": ("integer", "Timeout in Sekunden pro LLM-Request (>0)."),
    "TUTOR_LLM_TEMPERATURE": ("number", "Angeforderte Temperatur (0..2)."),
    "TUTOR_LLM_MAX_TOKENS": ("integer", "Maximale Ausgabetokens pro Tutor-Aufruf (1..32768)."),
    "TUTOR_LLM_RETRY_DELAY": ("number", "Pause vor einem Provider-Fallback in Sekunden (>=0)."),
    "TUTOR_LLM_DISABLE_THINKING": ("boolean", "Thinking-Unterdrueckung anfordern (Providerwirkung nicht garantiert)."),
    "CONTEXT_OPTIONS": ("csv", "Kontextfelder des Tutors; mit Komma getrennt. Loesungsfelder brauchen auch Stufenfreigabe."),
    "TUTOR_STAGE0_CONTEXT_OPTIONS": ("csv", "Maximal sichtbare Kontextfelder auf Stufe 0; aktiviert keine deaktivierten Felder."),
    "DEBUG_MODE": ("boolean", "HTML-Debugbereich anzeigen (keine Zugriffskontrolle)."),
    "MAX_STUDENT_ANSWER_LENGTH": ("integer", "Maximale Laenge der ersten Studierendenantwort."),
    "MAX_QUESTION_TEXT_LENGTH": ("integer", "Maximale Laenge der Moodle-Aufgabenstellung."),
    "MAX_CHAT_MESSAGE_LENGTH": ("integer", "Maximale Laenge einer Chatnachricht."),
    "MAX_HISTORY_MESSAGES": ("integer", "Anzahl der letzten Nachrichten im Prompt."),
    "MAX_HINT_LEVEL": ("integer", "Hoechste Stufe (0..32); Policy muss alle aktiven Stufen enthalten."),
    "TUTOR_START_LEVEL": ("integer", "Feste Startstufe (0..MAX_HINT_LEVEL)."),
    "TUTOR_START_MODE": ("text", "fixed oder individual; individual fuehrt eine eigene Modellauswahl aus."),
    "TUTOR_DIAGNOSIS_MODE": ("text", "provided, model oder none; Modellhypothesen sind keine STACK-Evidenz."),
    "TUTOR_POLICY_MODE": ("text", "tutor oder general."),
    "TUTOR_RESPONSE_FORMAT": ("text", "text oder structured (JSON-Antwort)."),
    "TUTOR_RULES_ID": ("text", "Nichtleeres Label fuer die Regelbedingung; kein Qualitaetsnachweis."),
    "TUTOR_ASK_ACTIVATING_QUESTION": ("boolean", "Aktivierende Rueckfrage als Tutorregel."),
    "TUTOR_HIDE_HINT_LEVEL": ("boolean", "Interne Stufe in der Tutorantwort nicht nennen."),
    "TUTOR_ENFORCE_WORD_LIMIT": ("boolean", "Wortlimit als Tutor-Promptregel aktivieren."),
    "TUTOR_LATEX_NOTATION": ("boolean", "LaTeX-Notation in Tutorantworten anfordern."),
    "TUTOR_EXTRA_RULES": ("object", "Zusatzregeln je Stufe oder 'all': JSON-Objekt mit Listen nichtleerer Regeln."),
    "TUTOR_ADAPTIVE_ENABLED": ("boolean", "Adaptive Erhoehung erst bei neuer Interaktion und Signal."),
    "TUTOR_ADAPTIVE_AFTER_SECONDS": ("number", "Zeitgrenze fuer Adaption in Sekunden (>=0)."),
    "TUTOR_ADAPTIVE_STEP": ("integer", "Stufenschritt bei Adaption (>0)."),
    "TUTOR_ADAPTIVE_MAX_LEVEL": ("integer", "Maximale adaptive Stufe (<=MAX_HINT_LEVEL)."),
    "TUTOR_ADAPTIVE_CONFUSION_PHRASES": ("csv", "Kommagetrennte Selbstbericht-Phrasen; Zeit allein reicht nicht."),
    "EVALUATION_API_ENABLED": ("boolean", "Geschuetzte Evaluation-API aktivieren; braucht Credential aus .env."),
    "EVALUATION_JUDGE_LLM": ("text", "Expliziter Judge-Modellalias; leer deaktiviert die Judge-Auswahl."),
    "EVALUATION_LLM_API_MODE": ("text", "Judge-Backend; leer folgt dem Tutor-Backend."),
    "EVALUATION_JUDGE_TEMPERATURE": ("number", "Angeforderte Judge-Temperatur (0..2)."),
    "EVALUATION_JUDGE_MAX_TOKENS": ("integer", "Judge-Tokenlimit (1..32768)."),
}

_SETTINGS_CHOICES = {
    "TUTOR_START_MODE": {"fixed", "individual"},
    "TUTOR_DIAGNOSIS_MODE": {"provided", "model", "none"},
    "TUTOR_POLICY_MODE": {"tutor", "general"},
    "TUTOR_RESPONSE_FORMAT": {"text", "structured"},
}
_SETTINGS_BOUNDS = {
    "MAX_HINT_LEVEL": (0, 32), "TUTOR_START_LEVEL": (0, 32),
    "TUTOR_ADAPTIVE_MAX_LEVEL": (0, 32),
    "TUTOR_LLM_MAX_TOKENS": (1, 32768),
    "EVALUATION_JUDGE_MAX_TOKENS": (1, 32768),
    "TUTOR_LLM_TEMPERATURE": (0, 2),
    "EVALUATION_JUDGE_TEMPERATURE": (0, 2),
    "TUTOR_LLM_RETRY_DELAY": (0, None),
    "TUTOR_ADAPTIVE_AFTER_SECONDS": (0, None),
}
_SETTINGS_POSITIVE = {
    "TUTOR_LLM_TIMEOUT", "MAX_STUDENT_ANSWER_LENGTH", "MAX_QUESTION_TEXT_LENGTH",
    "MAX_CHAT_MESSAGE_LENGTH", "MAX_HISTORY_MESSAGES", "TUTOR_ADAPTIVE_STEP",
}
_SETTINGS_CONTEXT_NAMES = frozenset({
    "question_text", "student_answer", "diagnosis_code", "prt_feedback", "score",
    "learning_goals", "math_rules", "solution_steps", "final_answer", "chat_history",
})

SETTINGS_PATH = Path(os.getenv("TUTOR_SETTINGS_PATH", str(BASE_DIR / "config" / "settings.json")))


def _unique_settings_keys(pairs: List[tuple]) -> Dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Doppelter JSON-Schluessel: {key}")
        result[key] = value
    return result


def validate_settings(data: Dict) -> Dict:
    """Prueft die bearbeitbaren JSON-Defaults; keine Secrets oder URLs."""
    if not isinstance(data, dict):
        raise ValueError("Konfiguration muss ein JSON-Objekt sein")
    for name, value in data.items():
        if name not in SETTINGS:
            raise ValueError(f"Nicht erlaubte Einstellung {name!r} (Schluessel/URLs nur in .env)")
        kind = SETTINGS[name][0]
        valid = (
            (kind in {"text", "csv"} and isinstance(value, str))
            or (kind == "boolean" and type(value) is bool)
            or (kind == "integer" and type(value) is int)
            or (kind == "number" and type(value) in (int, float) and math.isfinite(value))
            or (kind == "object" and isinstance(value, dict))
        )
        if not valid:
            raise ValueError(f"{name}: JSON-Typ {kind} erwartet")
        if name in _SETTINGS_BOUNDS:
            low, high = _SETTINGS_BOUNDS[name]
            if value < low or (high is not None and value > high):
                raise ValueError(f"{name}: Wert ausserhalb {low}..{high}")
        if name in _SETTINGS_POSITIVE and value < 1:
            raise ValueError(f"{name}: positive Ganzzahl erwartet")
        if name in _SETTINGS_CHOICES and value.strip().lower() not in _SETTINGS_CHOICES[name]:
            raise ValueError(f"{name}: erlaubt sind {sorted(_SETTINGS_CHOICES[name])}")
        if name == "TUTOR_PROMT_REVISION":
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}", value.strip()):
                raise ValueError(f"{name}: ungueltige Revisions-ID")
        if name == "TUTOR_RULES_ID" and not value.strip():
            raise ValueError(f"{name}: nichtleerer Text erwartet")
        if name in {"CONTEXT_OPTIONS", "TUTOR_STAGE0_CONTEXT_OPTIONS"}:
            for item in value.replace(";", ",").split(","):
                item = item.strip().lower().replace("-", "_").removeprefix("include_")
                if item and item not in _SETTINGS_CONTEXT_NAMES:
                    raise ValueError(f"{name}: unbekannte Kontextoption {item!r}")
    maximum = data.get("MAX_HINT_LEVEL", 4)
    for name in ("TUTOR_START_LEVEL", "TUTOR_ADAPTIVE_MAX_LEVEL"):
        if name in data and data[name] > maximum and "MAX_HINT_LEVEL" in data:
            raise ValueError(f"{name}: groesser als MAX_HINT_LEVEL")
    return data


def read_settings(path: Optional[Path] = None) -> Dict:
    """Laedt die JSON-Datei mit strikter Schluessel- und Typvalidierung."""
    if path is None:
        path = SETTINGS_PATH
    try:
        content = Path(path).read_text(encoding="utf-8")
        data = json.loads(content, object_pairs_hook=_unique_settings_keys,
                          parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise RuntimeError(f"Konfigurationsdatei {path} ungueltig: {error}") from error
    try:
        return validate_settings(data)
    except ValueError as error:
        raise RuntimeError(f"Konfigurationsdatei {path} ungueltig: {error}") from error


def _settings_env_value(name: str, default: str, settings: Dict) -> str:
    """JSON-Werte an die bestehenden Parser fuer Umgebungswerte uebergeben."""
    value = settings.get(name)
    if value is None:
        return default
    if type(value) is bool:
        return "1" if value else "0"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)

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

# JSON-Defaults fuer nicht-geheime Einstellungen; .env/Prozessumgebung gewinnt.
_JSON_SETTINGS = read_settings()


def _get(name: str, default: str) -> str:
    return os.getenv(name, _settings_env_value(name, default, _JSON_SETTINGS))


def _env_bool(name: str, default: bool) -> bool:
    value = _get(name, "1" if default else "0").strip().lower()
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
        value = int(_get(name, str(default)).strip())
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
        value = float(_get(name, str(default)).strip())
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
    value = _get(name, default).strip().lower()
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

# Versionierte Prompttexte (app/prompt_texts.py). Eine Datei, oberster
# Schluessel ist die Revision; TUTOR_PROMT_REVISION waehlt sie aus.
# Unbekannte Revision oder ungueltige Datei = Startfehler (fail-fast).
_prompts_path = os.getenv("TUTOR_PROMPTS_PATH", "config/promts/prompts.json").strip()
if not _prompts_path:
    raise RuntimeError("TUTOR_PROMPTS_PATH darf nicht leer sein")
PROMPTS_PATH = Path(_prompts_path)
if not PROMPTS_PATH.is_absolute():
    PROMPTS_PATH = BASE_DIR / PROMPTS_PATH

TUTOR_PROMT_REVISION = _get("TUTOR_PROMT_REVISION", "r1").strip()
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,31}", TUTOR_PROMT_REVISION):
    raise RuntimeError(
        "TUTOR_PROMT_REVISION muss 1 bis 32 Zeichen aus [A-Za-z0-9_.-] sein "
        "und mit einem alphanumerischen Zeichen beginnen"
    )

# Tutor-LLM-Konfiguration (TUTOR_LLM_*; siehe AGENTS.md):
#   TUTOR_LLM_API_MODE: saia | ollama
#   TUTOR_LLM_BASE_URL: Basis-URL inkl. ggf. /v1
#   TUTOR_LLM_API_KEY:  nur lokal in code/.env setzen
TUTOR_LLM_API_MODE = _get(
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

TUTOR_LLM_MODEL = _get(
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
    for model in _get(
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
    _get("CONTEXT_OPTIONS", _DEFAULT_CONTEXT_OPTIONS)
)

TUTOR_STAGE0_CONTEXT_OPTIONS: Dict[str, bool] = _parse_context_options(
    _get(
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
TUTOR_RULES_ID = _get("TUTOR_RULES_ID", "default-policy").strip()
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
    _get("TUTOR_EXTRA_RULES", ""), MAX_HINT_LEVEL
)

TUTOR_ADAPTIVE_ENABLED = _env_bool("TUTOR_ADAPTIVE_ENABLED", False)
TUTOR_ADAPTIVE_AFTER_SECONDS = _env_float("TUTOR_ADAPTIVE_AFTER_SECONDS", 120.0, 0.0)
TUTOR_ADAPTIVE_STEP = _env_int("TUTOR_ADAPTIVE_STEP", 1, 1)
TUTOR_ADAPTIVE_MAX_LEVEL = _env_int(
    "TUTOR_ADAPTIVE_MAX_LEVEL", MAX_HINT_LEVEL, MIN_HINT_LEVEL, MAX_HINT_LEVEL
)
TUTOR_ADAPTIVE_CONFUSION_PHRASES: List[str] = list(dict.fromkeys(
    phrase.strip().lower()
    for phrase in _get(
        "TUTOR_ADAPTIVE_CONFUSION_PHRASES",
        "ich verstehe nicht,keine ahnung,ich weiss nicht,no idea"
    ).replace(";", ",").split(",")
    if phrase.strip()
))

EVALUATION_API_ENABLED = _env_bool("EVALUATION_API_ENABLED", False)
EVALUATION_JUDGE_LLM = _get("EVALUATION_JUDGE_LLM", "").strip()

# Optionale separate API fuer die Evaluation (Kostenverteilung):
# leer bedeutet, dass der Judge denselben Endpoint wie der Tutor
# (TUTOR_LLM_BASE_URL) und denselben Key (TUTOR_LLM_API_KEY) nutzt.
# Basis-Endpoint, Key und API-Modus koennen abweichen; die
# Modellallowlist bleibt gemeinsam konfiguriert.
EVALUATION_LLM_BASE_URL = os.getenv("EVALUATION_LLM_BASE_URL", "").strip().rstrip("/")
EVALUATION_LLM_API_KEY = os.getenv("EVALUATION_LLM_API_KEY", "").strip()
# Leer = TUTOR_LLM_API_MODE. Erlaubt z. B. Tutor auf saia (OpenAI-
# kompatibel) und Judge nativ auf anthropic (POST /v1/messages).
EVALUATION_LLM_API_MODE = _get("EVALUATION_LLM_API_MODE", "").strip().lower()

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
