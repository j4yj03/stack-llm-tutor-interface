"""Versionierte Prompttexte des Tutors und der Judge-Rubriken.

Die Texte liegen als Daten in einer einzigen JSON-Datei (Standard:
``config/promts/prompts.json``). Oberster Schluessel ist die Revision
(``TUTOR_PROMT_REVISION``); eine Revision enthaelt genau die Textbausteine,
die ``app/prompt_builder.py`` zusammensetzt.

Grenzen und Regeln:

* Die Texte sind **literale Daten mit benannten Platzhaltern**, kein Template
  und kein Python-Ausdruck. Ersetzt werden ausschliesslich die unten
  deklarierten Platzhalter (reines ``str.replace``, kein ``format``/``eval``).
* Jede Abweichung (fehlender Schluessel, falscher Typ, leerer Text, unbekannter
  Platzhalter, unbekannte Revision) verhindert den Start (fail-fast).
* Die manuelle Skala erhaelt ihre Rubrik-ID aus der Revision:
  ``manual-judge-<TUTOR_PROMT_REVISION>`` (Standard ``manual-judge-r1``).
  Die ID belegt damit, welcher Rubriktext galt; aeltere Logs mit
  ``manual-judge-1.1`` (und der Zwischenrubrik der 1.0-Logs) bleiben
  historisch und werden nie umetikettiert. ``judge-rubric-1.0-v2`` bleibt
  stabile Logidentitaet der protocol-2-Rubrik.
* Eine Revision ist eine konfigurierte Bedingung, kein Qualitaetsnachweis.
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Mapping, Optional

# Benannte Platzhalter je Schluessel; alles andere ist ein Fehler.
PLACEHOLDERS: Dict[str, frozenset] = {
    "role_tutor": frozenset({
        "hint_level",
        "level_name",
        "level_goal",
        "level_may_include",
        "level_must_not_include",
    }),
    "rule_word_limit": frozenset({"max_words"}),
}

# Pflichtfelder einer Revision (Reihenfolge nur zur Lesbarkeit).
TUTOR_TEXT_KEYS = (
    "role_tutor",
    "role_general",
    "rules_heading",
    "empty_list",
    "user_message_empty",
    "rule_no_reevaluation",
    "rule_diagnosis_none",
    "rule_follow_up",
    "rule_diagnostic_question",
    "rule_hide_hint_level",
    "rule_word_limit",
    "rule_activating_question",
    "rule_latex_notation",
    "rule_structured_output",
    "rule_structured_hypothesis_model",
    "rule_structured_hypothesis_null",
    "rule_output_tutor",
    "rule_output_general",
)
TUTOR_LIST_KEYS = (
    "rules_base",
    "rules_diagnosis_provided",
    "rules_diagnosis_model",
)
SECTION_KEYS = (
    "question_text",
    "student_answer",
    "diagnosis_prt",
    "diagnosis_provided",
    "feedback_prt",
    "feedback_provided",
    "score",
    "learning_goals",
    "math_rules",
    "solution_steps",
    "final_answer",
    "current_message",
)
JUDGE_KEYS = ("rubric_system", "manual_scale_system")

_PLACEHOLDER_PATTERN = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_MAX_TEXT_LENGTH = 20000


class PromptTextError(RuntimeError):
    """Ungueltige oder fehlende Prompttexte (verhindert den Start)."""


# Die manuelle Skala erhaelt ihre Rubrik-ID je Revision; damit belegt die ID,
# welcher Rubriktext galt (Historie mit "manual-judge-1.1" bleibt historisch).
MANUAL_SCALE_RULE_ID_PREFIX = "manual-judge-"


def _check_text(value, where: str, allowed: frozenset = frozenset()) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PromptTextError(f"{where}: nichtleerer Text erwartet")
    if len(value) > _MAX_TEXT_LENGTH:
        raise PromptTextError(
            f"{where}: hoechstens {_MAX_TEXT_LENGTH} Zeichen erlaubt"
        )
    unknown = sorted(set(_PLACEHOLDER_PATTERN.findall(value)) - set(allowed))
    if unknown:
        raise PromptTextError(
            f"{where}: unbekannte Platzhalter {unknown}; erlaubt sind "
            f"{sorted(allowed)}"
        )
    return value


class PromptTexts:
    """Geladene, validierte Texte genau einer Revision."""

    def __init__(
        self,
        revision: str,
        description: str,
        tutor: Dict[str, object],
        judge: Dict[str, str],
        source: Optional[Path] = None,
    ) -> None:
        self.revision = revision
        self.description = description
        self._tutor = tutor
        self._judge = judge
        self.source = source

    @property
    def manual_scale_rule_id(self) -> str:
        """Rubrik-ID der manuellen Skala dieser Revision: manual-judge-<Revision>."""
        return MANUAL_SCALE_RULE_ID_PREFIX + self.revision

    # -- Tutor -------------------------------------------------------------
    def text(self, key: str) -> str:
        """Einzelner Textbaustein ohne Platzhalterersetzung."""
        return str(self._tutor[key])

    def rules(self, key: str) -> List[str]:
        """Kopie einer Regelliste (der Aufrufer darf sie veraendern)."""
        return list(self._tutor[key])  # type: ignore[arg-type]

    def section(self, key: str) -> str:
        return str(self._tutor["sections"][key])  # type: ignore[index]

    def fill(self, key: str, **values: object) -> str:
        """Ersetzt ausschliesslich die deklarierten Platzhalter (kein format)."""
        allowed = PLACEHOLDERS.get(key, frozenset())
        unknown = sorted(set(values) - set(allowed))
        if unknown:
            raise PromptTextError(f"{key}: unbekannte Platzhalter {unknown}")
        text = self.text(key)
        for name in allowed:
            if name in values:
                text = text.replace("{" + name + "}", str(values[name]))
        return text

    # -- Judge -------------------------------------------------------------
    def judge_text(self, key: str) -> str:
        return self._judge[key]

    def summary(self) -> Dict[str, object]:
        """Metadaten fuer Antworten/Manifeste (nie der Prompttext selbst)."""
        return {
            "revision": self.revision,
            "description": self.description,
            "source": self.source.name if self.source else None,
        }


def parse_prompt_texts(data: Mapping, revision: str, source: Optional[Path] = None) -> PromptTexts:
    """Validiert genau eine Revision aus einem geladenen Promptdokument."""
    if not isinstance(data, Mapping) or not data:
        raise PromptTextError("Promptdatei muss ein nichtleeres JSON-Objekt sein")
    if revision not in data:
        raise PromptTextError(
            "Unbekannte TUTOR_PROMT_REVISION " + repr(revision)
            + "; vorhandene Revisionen: " + repr(sorted(map(str, data)))
        )
    entry = data[revision]
    if not isinstance(entry, Mapping):
        raise PromptTextError(f"Revision {revision!r}: Objekt erwartet")
    unknown = sorted(set(entry) - {"description", "tutor", "judge"})
    if unknown:
        raise PromptTextError(f"Revision {revision!r}: unbekannte Felder {unknown}")

    raw_tutor = entry.get("tutor")
    raw_judge = entry.get("judge")
    if not isinstance(raw_tutor, Mapping) or not isinstance(raw_judge, Mapping):
        raise PromptTextError(f"Revision {revision!r}: 'tutor' und 'judge' erforderlich")

    allowed_tutor = set(TUTOR_TEXT_KEYS) | set(TUTOR_LIST_KEYS) | {"sections"}
    missing = sorted(allowed_tutor - set(raw_tutor))
    if missing:
        raise PromptTextError(f"Revision {revision!r}: fehlende Tutortexte {missing}")
    extra = sorted(set(raw_tutor) - allowed_tutor)
    if extra:
        raise PromptTextError(f"Revision {revision!r}: unbekannte Tutortexte {extra}")

    tutor: Dict[str, object] = {}
    for key in TUTOR_TEXT_KEYS:
        tutor[key] = _check_text(
            raw_tutor[key], f"{revision}.tutor.{key}", PLACEHOLDERS.get(key, frozenset())
        )
    for key in TUTOR_LIST_KEYS:
        values = raw_tutor[key]
        if not isinstance(values, list) or not values:
            raise PromptTextError(f"{revision}.tutor.{key}: nichtleere Liste erwartet")
        cleaned: List[str] = []
        for index, item in enumerate(values):
            text = _check_text(item, f"{revision}.tutor.{key}[{index}]")
            if text in cleaned:
                raise PromptTextError(f"{revision}.tutor.{key}: doppelte Regel")
            cleaned.append(text)
        tutor[key] = cleaned

    raw_sections = raw_tutor["sections"]
    if not isinstance(raw_sections, Mapping):
        raise PromptTextError(f"{revision}.tutor.sections: Objekt erwartet")
    missing = sorted(set(SECTION_KEYS) - set(raw_sections))
    extra = sorted(set(raw_sections) - set(SECTION_KEYS))
    if missing or extra:
        raise PromptTextError(
            f"{revision}.tutor.sections: fehlend {missing}, unbekannt {extra}"
        )
    tutor["sections"] = {
        key: _check_text(raw_sections[key], f"{revision}.tutor.sections.{key}")
        for key in SECTION_KEYS
    }

    missing = sorted(set(JUDGE_KEYS) - set(raw_judge))
    extra = sorted(set(raw_judge) - set(JUDGE_KEYS))
    if missing or extra:
        raise PromptTextError(
            f"Revision {revision!r}: judge fehlend {missing}, unbekannt {extra}"
        )
    judge = {
        key: _check_text(raw_judge[key], f"{revision}.judge.{key}")
        for key in JUDGE_KEYS
    }

    description = entry.get("description", "")
    if not isinstance(description, str) or len(description) > 1000:
        raise PromptTextError(f"Revision {revision!r}: 'description' ist ein kurzer Text")
    return PromptTexts(revision, description, tutor, judge, source)


def available_revisions(path: Path) -> List[str]:
    """Revisionsschluessel der Datei (offline, ohne Validierung der Texte)."""
    return sorted(str(key) for key in _read_document(Path(path)))


def _read_document(path: Path) -> Dict:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as error:
        raise PromptTextError("Promptdatei nicht lesbar: " + str(path)) from error
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise PromptTextError(
            "Promptdatei ist kein gueltiges JSON (" + str(path) + "): " + str(error)
        ) from None
    if not isinstance(data, dict):
        raise PromptTextError("Promptdatei muss ein JSON-Objekt sein: " + str(path))
    return data


def load_prompt_texts(path: Path, revision: str) -> PromptTexts:
    """Laedt und validiert eine Revision; jeder Fehler ist ein Startfehler."""
    path = Path(path)
    return parse_prompt_texts(_read_document(path), revision, path)


# Aktive Revision des Prozesses. Module lesen das Attribut zur Laufzeit
# (app.prompt_texts.PROMPT_TEXTS), damit Tests es ersetzen koennen.
from app import config  # noqa: E402  (zirkelfrei: config importiert dieses Modul nicht)

PROMPT_TEXTS = load_prompt_texts(config.PROMPTS_PATH, config.TUTOR_PROMT_REVISION)
