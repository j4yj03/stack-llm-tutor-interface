"""Konsolidiertes Experiment der manuellen Skala (Teil A, Revision 5).

Ein Experiment ist ein Ordner `runs/manual/<EXPERIMENT_ID>/` mit einer Kopie der
Vorlage (`workbook.xlsx`), dem Manifest `experiment.json`, Logs und Backups.
Die Vorlage selbst wird nie beschrieben, sofern nicht `normalize_template(...,
write=True)` ausdruecklich ausgefuehrt wird.

Grenzen dieses Moduls:
- keine direkten Provider-Aufrufe; Tutor-Antworten kommen von `POST /api/tutor/start`,
  Bewertungen von der geschuetzten Route `/api/evaluation/judge` mit der Rubrik
  der manuellen Skala (ueber `evaluation.judge`);
- kein Import von `app.main`, keine Datenbank, kein LLM-Client;
- Live-Aufrufe nur mit `execute_live=True` (das Notebook setzt es nach dem Gate);
- Human- und Judge-Werte bleiben getrennte Spalten (E/F bzw. G/H), nie gepoolt.
"""

import csv
import hashlib
import json
import os
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Literal, Optional, Sequence, Tuple

import openpyxl
import pandas as pd
from openpyxl.utils import get_column_letter, column_index_from_string
from pydantic import BaseModel, ConfigDict, Field

from evaluation.judge_export import ensure_tutor_llm_headers
from evaluation.judge import (
    JudgeError,
    _request_transport,
    _parse_context_flags,
    read_stack_status,
    run_judge,
)
from evaluation.models import PROFILE_FLAG_NAMES

CODE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CODE_DIR.parent
DEFAULT_TEMPLATE = (
    REPO_ROOT / "docs" / "eval" / "manuell_erstantworten" / "vorlage_neue_runde.xlsx"
)
DEFAULT_TASK = CODE_DIR / "tasks" / "ableitung_kettenregel_cos_002.json"
DEFAULT_HYPOTHESES = (
    REPO_ROOT / "docs" / "eval" / "kettenregel_klausur2_wise25_26" / "hypothesen.json"
)
QUESTION_ID = "ableitung_kettenregel_cos_002"
SCHEMA_VERSION = "manual-experiment-1"
EXPERIMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")
SHEET_PATTERN = re.compile(r"R\d{2}")
STATUS_VALUES = ("Richtig", "Falsch", "Nicht beantwortet")
MAX_LEVEL_VALUE = 32  # obere Schranke des Schemas; aktive Stufen prueft der Server (Preflight)
MIN_JUDGE_MAX_TOKENS = 3000  # Befund I-15: Realrunde brauchte 3000 Tokens
MAX_CONSECUTIVE_ERRORS = 3
TOKEN_HEADER_ESTIMATED = "Token Antwort (geschätzt)"
TOKEN_HEADER_MEASURED = "Token Antwort (gemessen)"
TOKEN_HEADER_MIXED = "Token Antwort (gemischt)"
LEGACY_TOKEN_HEADERS = ("Token (geschätzt)", "Token (gemessen)", "Token Antwort (geschätzt)",
                        "Token Antwort (gemessen)", "Token Antwort (gemischt)")
# Spalte D nach dem Provider-Abgleich: "<Tokens der Anfrage> (€<Kosten>)". Ohne Kostenwert "(€–)".
MEASURED_TOKEN_PATTERN = re.compile(r"^(\d+) \(€([0-9.]+|–)\)$")
# Übersicht!A1 trägt die beobachtete Promptrevision (die Nummernspalte braucht
# keinen Titel). Die Summary erbt die Zelle beim Kopieren (extract_summary.py).
OVERVIEW_REVISION_CELL = (1, 1)
OVERVIEW_NUMBER_HEADER = "#"
TUTOR_SYSTEMPROMPT_TITLE = "Tutor LLM Systempromt"
LEGACY_TUTOR_SYSTEMPROMPT_TITLE = "LLM Systempromt"
LEVEL_PROMPT_MARKER = "AKTUELLE HILFESTUFE:"
RULES_PROMPT_MARKER = "ALLGEMEINE REGELN:"
TUTOR_LOG = "tutor_log.csv"
JUDGE_LOG = "judge_log.csv"
PROVIDER_LOG = "provider_usage_log.csv"
TUTOR_LOG_COLUMNS = [
    "timestamp_utc", "blatt", "hilfestufe", "outcome", "model_requested",
    "model_returned", "chat_id", "config_sha256", "antwort_sha256",
    "http_status", "fehler", "sent_utc",
]

STANDARD_CONTEXT: Dict[str, bool] = {
    name: name in {"include_question_text", "include_student_answer"}
    for name in PROFILE_FLAG_NAMES
}
STANDARD_CONTEXT_JSON = json.dumps(STANDARD_CONTEXT, indent=2, ensure_ascii=False)

PostFn = Callable[[str, dict, float], Tuple[Optional[int], Optional[dict], Optional[str]]]
GetFn = Callable[[str, float], Tuple[Optional[int], Optional[dict], Optional[str]]]


class ExperimentError(Exception):
    """Fehler des manuellen Experiments (Konfiguration, Identitaet, Vorlage, Live-Gate)."""


# --------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------

class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ManifestTemplate(_Strict):
    path: str
    sha256: str
    normalized: bool


class ManifestTask(_Strict):
    path: str
    sha256: str
    question_id: str


class ManifestHypotheses(_Strict):
    path: str
    sha256: str


class ManifestSelection(_Strict):
    sheets: List[str]
    levels: List[int]


class ManifestRequested(_Strict):
    tutor_model: str = ""
    judge_model: str = ""


class ManifestObserved(_Strict):
    config_sha256: Optional[str] = None
    tutor_model: Optional[str] = None
    manual_judge_rule_id: Optional[str] = None
    judge_model_configured: Optional[str] = None
    hint_policy: Optional[dict] = None
    # Beobachtete Prompttextrevision des Servers (TUTOR_PROMT_REVISION).
    # Sie steckt NICHT im config_sha256; die Drift wird hier separat geprüft.
    prompt_revision: Optional[str] = None


class ExperimentManifest(_Strict):
    schema_version: Literal["manual-experiment-1"]
    experiment_id: str
    description: str = ""
    created_utc: str
    standard_context: Dict[str, bool]
    standard_context_sha256: str
    template: ManifestTemplate
    task: ManifestTask
    hypotheses: ManifestHypotheses
    selection: ManifestSelection
    requested: ManifestRequested
    observed: ManifestObserved = Field(default_factory=ManifestObserved)


# --------------------------------------------------------------------------
# Hilfsfunktionen
# --------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_experiment_id(experiment_id: str) -> str:
    if not isinstance(experiment_id, str) or not EXPERIMENT_ID_PATTERN.fullmatch(experiment_id):
        raise ExperimentError(
            "Ungültige EXPERIMENT_ID "
            + repr(experiment_id)
            + " (erlaubt: ^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$)"
        )
    return experiment_id


def experiments_root() -> Path:
    """Wurzel der Experimente; TUTOR_EVALUATION_RUNS überschreibt den Standardordner."""
    base = os.environ.get("TUTOR_EVALUATION_RUNS", "").strip()
    root = Path(base) if base else CODE_DIR / "evaluation" / "runs"
    return root / "manual"


def experiment_dir(experiment_id: str) -> Path:
    return experiments_root() / validate_experiment_id(experiment_id)


def normalize_levels(levels: Sequence[int]) -> List[int]:
    values = list(levels)
    if not values:
        raise ExperimentError("Mindestens eine Hilfestufe ist erforderlich")
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ExperimentError("Hilfestufen müssen ganze Zahlen sein: " + repr(value))
        if not 0 <= value <= MAX_LEVEL_VALUE:
            raise ExperimentError("Hilfestufe außerhalb 0..%d: %d" % (MAX_LEVEL_VALUE, value))
    if len(set(values)) != len(values):
        raise ExperimentError("Hilfestufen dürfen sich nicht wiederholen: " + repr(values))
    return sorted(values)


# --------------------------------------------------------------------------
# Vorlage lesen, prüfen, normalisieren
# --------------------------------------------------------------------------

def read_sheets(workbook) -> Dict[str, dict]:
    """Liest alle Rxx-Blätter (toleranter Kontextflag-Parser; Fehler als Eintrag)."""
    sheets: Dict[str, dict] = {}
    for name in workbook.sheetnames:
        if not SHEET_PATTERN.fullmatch(name):
            continue
        ws = workbook[name]
        try:
            context, context_error = _parse_context_flags(ws.cell(row=2, column=3).value), None
        except JudgeError as error:
            context, context_error = None, str(error)
        answer_raw = ws.cell(row=2, column=2).value
        levels = {}
        for row in range(7, (ws.max_row or 6) + 1):
            value = ws.cell(row=row, column=1).value
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            levels[int(value)] = {
                "row": row,
                "answer_filled": ws.cell(row=row, column=3).value not in (None, ""),
            }
        sheets[name] = {
            "question_text": ws.cell(row=2, column=1).value,
            "answer": str(answer_raw).strip() if answer_raw is not None else "",
            "context": context,
            "context_error": context_error,
            "levels": levels,
        }
    return sheets


def sendable_sheets(sheets: Dict[str, dict]) -> List[str]:
    return sorted(name for name, entry in sheets.items() if entry["answer"])


def nonstandard_sheets(sheets: Dict[str, dict]) -> List[str]:
    """Sendbare Blätter, deren Kontext nicht exakt dem Standard entspricht."""
    return [
        name for name in sendable_sheets(sheets)
        if sheets[name]["context"] != STANDARD_CONTEXT
    ]


def consistency_problems(workbook, sheets: Dict[str, dict]) -> List[str]:
    """Strikte Prüfung (A2): Aufgabentext, Antwort Rxx!B2 == Übersicht!C, Status."""
    problems: List[str] = []
    sendable = sendable_sheets(sheets)
    if len({sheets[name]["question_text"] for name in sendable}) > 1:
        problems.append("Aufgabentext (A2) ist zwischen sendbaren Blättern uneinheitlich")
    status = read_stack_status(workbook)
    answers: Dict[str, str] = {}
    if "Übersicht" in workbook.sheetnames:
        overview = workbook["Übersicht"]
        for row in range(2, (overview.max_row or 1) + 1):
            name = overview.cell(row=row, column=2).value
            if name:
                answers[str(name).strip()] = str(overview.cell(row=row, column=3).value or "").strip()
    for name in sendable:
        raw = status.get(name, {}).get("status")
        if raw is None:
            problems.append(name + ": kein Eintrag in Übersicht")
        elif raw not in STATUS_VALUES:
            problems.append(name + ": unbekannter STACK-Status " + repr(raw))
        if name in answers and answers[name] != sheets[name]["answer"]:
            problems.append(name + ": Antwort in Übersicht weicht von Rxx!B2 ab")
    return problems


def normalize_template(
    template_path: Path = DEFAULT_TEMPLATE,
    *,
    write: bool = False,
    backup_dir: Optional[Path] = None,
) -> dict:
    """Einmalige Standardisierung der Vorlage (F2, Befunde I-01…I-04).

    Setzt C2 auf den Standardkontext, A6 auf `Hilfestufe` und den Aufgabentext
    leerer Versuchsblätter auf den Aufgabentext der sendbaren Blätter. Ohne
    `write=True` wird nichts geschrieben (Trockenlauf mit Diff). Mit Schreiben
    einmal Backup. Ausgabezellen, Übersicht, Hilfestufen und Antworten bleiben.
    """
    template_path = Path(template_path)
    if not template_path.is_file():
        raise ExperimentError("Vorlage fehlt: " + str(template_path))
    sha_before = sha256_file(template_path)
    workbook = openpyxl.load_workbook(template_path)
    sheets = read_sheets(workbook)
    sendable = sendable_sheets(sheets)
    if not sendable:
        raise ExperimentError("Kein sendbares Rxx-Blatt in der Vorlage")
    reference_questions = {sheets[name]["question_text"] for name in sendable}
    if len(reference_questions) != 1:
        raise ExperimentError("Aufgabentext der sendbaren Blätter ist uneinheitlich; nicht normalisiert")
    reference_question = reference_questions.pop()
    changes: List[dict] = []

    def _set(ws, sheet_name: str, row: int, column: int, value) -> None:
        old = ws.cell(row=row, column=column).value
        if old != value:
            changes.append({
                "blatt": sheet_name,
                "zelle": ws.cell(row=row, column=column).coordinate,
                "alt": old,
                "neu": value,
            })
            ws.cell(row=row, column=column, value=value)

    for name, entry in sheets.items():
        ws = workbook[name]
        _set(ws, name, 2, 3, STANDARD_CONTEXT_JSON)
        _set(ws, name, 6, 1, "Hilfestufe")
        if not entry["answer"]:
            _set(ws, name, 2, 1, reference_question)
        elif entry["question_text"] != reference_question:
            raise ExperimentError(
                name + ": Aufgabentext weicht ab; nicht automatisch normalisiert"
            )

    result = {
        "template": str(template_path),
        "sha256_before": sha_before,
        "changes": changes,
        "written": False,
        "sha256_after": None,
    }
    if write and changes:
        target_dir = Path(backup_dir) if backup_dir else template_path.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        backup = target_dir / (template_path.stem + ".backup-" + stamp + ".xlsx")
        if backup.exists():
            raise ExperimentError("Backup existiert bereits: " + str(backup))
        shutil.copy2(template_path, backup)
        workbook.save(template_path)
        result["written"] = True
        result["backup"] = str(backup)
        result["sha256_after"] = sha256_file(template_path)
    return result


def repair_workbook(
    path: Path,
    *,
    write: bool = False,
    backup_dir: Optional[Path] = None,
) -> dict:
    """Alte/defekte Experimentmappe auf den aktuellen Standard bringen.

    Wiederholt für Experimentmappen, was `normalize_template` für die Vorlage
    leistet (Befunde I-01…I-04): Kontextflags `C2` aller Rxx-Blätter auf den
    Standardkontext, `A6` auf `Hilfestufe`, Aufgabentext leerer Versuchsblätter
    auf die Aufgabe der sendbaren Blätter. Zusätzlich installiert sie die
    E7/F7-Spiegelformeln der Summary-Umstellung (F10), die alte Mappen fehlen.

    Ohne `write` (Standard) reiner Trockenlauf: Befunde und Änderungsliste,
    keine Schreibzugriffe. Mit `write=True` sichert die Standardisierung einmal
    vor dem ersten Schreiben (`backups/`) und die Spiegelformeln einmal je
    Sitzung; danach müssen die Blätter standardisiert sein, sonst
    ExperimentError. Konsistenzbefunde (Antworten, STACK-Status) sind
    Datenprobleme, werden nur gemeldet und blockieren die Reparatur nicht.

    Das Original einer importierten historischen Mappe bleibt unangetastet
    (Befund I-12): die Reparatur schreibt ausschließlich die Kopie im
    Experimentordner.
    """
    path = Path(path)
    if not path.is_file():
        raise ExperimentError("Arbeitsmappe nicht gefunden: " + str(path))
    workbook = openpyxl.load_workbook(path)
    sheets_data = read_sheets(workbook)
    vorher = {
        "nonstandard": nonstandard_sheets(sheets_data),
        "konsistenz": consistency_problems(workbook, sheets_data),
    }
    if not write:
        return {
            "written": False,
            "pfad": str(path),
            "vorher": vorher,
            "normalisierung": normalize_template(path, write=False),
            "spiegelformeln": None,
        }
    normalisierung = normalize_template(
        path, write=True,
        backup_dir=Path(backup_dir) if backup_dir else path.parent / "backups",
    )
    spiegelformeln = apply_human_mirror_formulas(path, make_backup=True)
    workbook = openpyxl.load_workbook(path)
    sheets_data = read_sheets(workbook)
    nachher = {
        "nonstandard": nonstandard_sheets(sheets_data),
        "konsistenz": consistency_problems(workbook, sheets_data),
    }
    if nachher["nonstandard"]:
        raise ExperimentError(
            "Reparatur unvollständig: " + ", ".join(nachher["nonstandard"])
        )
    return {
        "written": True,
        "pfad": str(path),
        "vorher": vorher,
        "normalisierung": normalisierung,
        "spiegelformeln": spiegelformeln,
        "nachher": nachher,
        "backup": normalisierung.get("backup"),
    }


# --------------------------------------------------------------------------
# Experiment anlegen, prüfen, Manifest
# --------------------------------------------------------------------------

def format_measured_tokens(tokens: int, cost_eur: Optional[float]) -> str:
    """Spaltenwert nach dem Provider-Abgleich: Tokens der Anfrage und EUR in Klammern."""
    cost_text = "€" + format(float(cost_eur), ".6f") if cost_eur is not None else "€–"
    return str(int(tokens)) + " (" + cost_text + ")"


def parse_measured_tokens(value) -> Optional[Tuple[int, Optional[float]]]:
    """(Tokens, Kosten oder None) aus einem gemessenen Spaltenwert; sonst None."""
    if not isinstance(value, str):
        return None
    match = MEASURED_TOKEN_PATTERN.fullmatch(value.strip())
    if not match:
        return None
    cost = None if match.group(2) == "–" else float(match.group(2))
    return int(match.group(1)), cost


def _refresh_token_header(ws) -> str:
    """Setzt D6 passend zum Inhalt der Stufenzeilen: gemessen, geschätzt oder gemischt."""
    measured = estimated = False
    for row in range(7, (ws.max_row or 6) + 1):
        value = ws.cell(row=row, column=4).value
        if parse_measured_tokens(value) is not None:
            measured = True
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            estimated = True
    if measured and estimated:
        title = TOKEN_HEADER_MIXED
    elif measured:
        title = TOKEN_HEADER_MEASURED
    elif estimated:
        title = TOKEN_HEADER_ESTIMATED
    else:
        return str(ws.cell(row=6, column=4).value or "")
    ws.cell(row=6, column=4, value=title)
    return title


def prepare_experiment_headers(workbook) -> None:
    """Titel E1/F1/G1/H1 ergänzen; D6 eindeutig benennen (I-10). Keine Werte in E2."""
    ensure_tutor_llm_headers(workbook, None)
    for name in workbook.sheetnames:
        if not SHEET_PATTERN.fullmatch(name):
            continue
        cell = workbook[name].cell(row=6, column=4)
        if cell.value in (None, "") or cell.value in LEGACY_TOKEN_HEADERS:
            cell.value = TOKEN_HEADER_ESTIMATED


def _resolve_selection(sheets: Dict[str, dict], requested: Sequence[str]) -> List[str]:
    sendable = sendable_sheets(sheets)
    if not requested:
        return sendable
    unknown = [name for name in requested if name not in sheets]
    if unknown:
        raise ExperimentError("Unbekannte Blätter: " + ", ".join(unknown))
    not_sendable = [name for name in requested if name not in sendable]
    if not_sendable:
        raise ExperimentError("Nicht sendbare Blätter (leere Antwort): " + ", ".join(not_sendable))
    return sorted(set(requested))


def _standard_context_sha() -> str:
    return _sha256_text(json.dumps(STANDARD_CONTEXT, sort_keys=True, ensure_ascii=False))


def _identity_differences(manifest: ExperimentManifest, current: dict) -> List[str]:
    diffs = []
    pairs = [
        ("Auswahl Blätter", manifest.selection.sheets, current["sheets"]),
        ("Auswahl Stufen", manifest.selection.levels, current["levels"]),
        ("Vorlagen-Hash", manifest.template.sha256, current["template_sha256"]),
        ("Aufgaben-Hash", manifest.task.sha256, current["task_sha256"]),
        ("Hypothesen-Hash", manifest.hypotheses.sha256, current["hypotheses_sha256"]),
        ("Standardkontext", manifest.standard_context_sha256, current["standard_sha256"]),
        ("Tutor-Modell (angefordert)", manifest.requested.tutor_model, current["tutor_model"]),
    ]
    for label, old, new in pairs:
        if old != new:
            diffs.append(label + ": gespeichert " + repr(old) + ", aktuell " + repr(new))
    return diffs


def init_experiment(
    experiment_id: str,
    *,
    description: str = "",
    tutor_model: str = "",
    levels: Sequence[int] = (0,),
    sheets: Sequence[str] = (),
    template_path: Path = DEFAULT_TEMPLATE,
    task_path: Path = DEFAULT_TASK,
    hypotheses_path: Path = DEFAULT_HYPOTHESES,
) -> dict:
    """Neues Experiment anlegen oder ein vorhandenes fortsetzen (Identität prüfen).

    Schreibt nur in den Experimentordner. Die Vorlage wird nie verändert.
    """
    directory = experiment_dir(experiment_id)
    levels = normalize_levels(levels)
    template_path = Path(template_path)
    task_path = Path(task_path)
    hypotheses_path = Path(hypotheses_path)
    workbook_path = directory / "workbook.xlsx"
    manifest_path = directory / "experiment.json"

    if not directory.exists():
        if not template_path.is_file():
            raise ExperimentError(
                "Vorlage fehlt: " + str(template_path)
                + ". Erzeugungsweg: cases-from-export → manual-export (siehe code/evaluation/README.md)."
            )
        workbook = openpyxl.load_workbook(template_path)
        sheets_data = read_sheets(workbook)
        bad = nonstandard_sheets(sheets_data)
        if bad:
            raise ExperimentError(
                "Vorlage nicht standardisiert (Blätter: " + ", ".join(bad)
                + "). Notebook-Zelle 'Vorlage normalisieren' zuerst im Trockenlauf prüfen."
            )
        problems = consistency_problems(workbook, sheets_data)
        if problems:
            raise ExperimentError("Konsistenzprüfung der Vorlage fehlgeschlagen: " + "; ".join(problems))
        selection = _resolve_selection(sheets_data, sheets)
        directory.mkdir(parents=True)
        (directory / "backups").mkdir()
        (directory / "derived").mkdir()
        shutil.copy2(template_path, workbook_path)
        copy = openpyxl.load_workbook(workbook_path)
        prepare_experiment_headers(copy)
        copy.save(workbook_path)
        manifest = ExperimentManifest(
            schema_version=SCHEMA_VERSION,
            experiment_id=experiment_id,
            description=description,
            created_utc=_utc_now(),
            standard_context=dict(STANDARD_CONTEXT),
            standard_context_sha256=_standard_context_sha(),
            template=ManifestTemplate(
                path=str(template_path), sha256=sha256_file(template_path), normalized=True
            ),
            task=ManifestTask(
                path=str(task_path), sha256=sha256_file(task_path), question_id=QUESTION_ID
            ),
            hypotheses=ManifestHypotheses(
                path=str(hypotheses_path), sha256=sha256_file(hypotheses_path)
            ),
            selection=ManifestSelection(sheets=selection, levels=levels),
            requested=ManifestRequested(tutor_model=tutor_model or "", judge_model=""),
        )
        write_manifest(directory, manifest)
        return {"created": True, "directory": str(directory), "workbook": str(workbook_path),
                "manifest": manifest, "selection": selection, "levels": levels}

    manifest = load_manifest(directory)
    if not workbook_path.is_file():
        raise ExperimentError("Experiment ohne workbook.xlsx: " + str(directory))
    copy = openpyxl.load_workbook(workbook_path)
    sheets_data = read_sheets(copy)
    bad = nonstandard_sheets(sheets_data)
    if bad:
        raise ExperimentError("Experiment-Mappe nicht standardisiert: " + ", ".join(bad))
    selection = _resolve_selection(sheets_data, sheets)
    current = {
        "sheets": selection,
        "levels": levels,
        "template_sha256": sha256_file(template_path) if template_path.is_file() else None,
        "task_sha256": sha256_file(task_path),
        "hypotheses_sha256": sha256_file(hypotheses_path),
        "standard_sha256": _standard_context_sha(),
        "tutor_model": tutor_model or "",
    }
    diffs = _identity_differences(manifest, current)
    if diffs:
        raise ExperimentError(
            "Experiment " + experiment_id + " existiert mit anderer Konfiguration — "
            + "neue EXPERIMENT_ID verwenden:\n  - " + "\n  - ".join(diffs)
        )
    if description and description != manifest.description:
        manifest.description = description
        write_manifest(directory, manifest)
    return {"created": False, "directory": str(directory), "workbook": str(workbook_path),
            "manifest": manifest, "selection": selection, "levels": levels}


def load_manifest(directory: Path) -> ExperimentManifest:
    path = Path(directory) / "experiment.json"
    if not path.is_file():
        raise ExperimentError("Kein Manifest in " + str(directory))
    try:
        return ExperimentManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, json.JSONDecodeError) as error:
        raise ExperimentError("Manifest ungültig: " + str(error)) from error


def write_manifest(directory: Path, manifest: ExperimentManifest) -> None:
    path = Path(directory) / "experiment.json"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(manifest.model_dump(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def describe_plan(
    *,
    template_path: Path = DEFAULT_TEMPLATE,
    sheets: Sequence[str] = (),
    levels: Sequence[int] = (0,),
    replace: bool = False,
) -> dict:
    """Offline-Vorschau ohne Schreibzugriff: Vorlagenstatus und Planmatrix."""
    levels = normalize_levels(levels)
    template_path = Path(template_path)
    if not template_path.is_file():
        return {"template_found": False, "template": str(template_path), "rows": []}
    workbook = openpyxl.load_workbook(template_path)
    sheets_data = read_sheets(workbook)
    bad = nonstandard_sheets(sheets_data)
    problems = consistency_problems(workbook, sheets_data)
    selection = _resolve_selection(sheets_data, sheets)
    return {
        "template_found": True,
        "template": str(template_path),
        "template_sha256": sha256_file(template_path),
        "standard": not bad,
        "nonstandard_sheets": bad,
        "consistency_problems": problems,
        "rows": plan_tutor_rows(sheets_data, selection, levels, replace),
    }


def plan_tutor_rows(
    sheets_data: Dict[str, dict], selected: Sequence[str], levels: Sequence[int], replace: bool
) -> List[dict]:
    rows = []
    for name in selected:
        entry = sheets_data[name]
        for level in levels:
            info = entry["levels"].get(level)
            if info is None:
                status = "fehlende_stufenzeile"
            elif not entry["answer"]:
                status = "übersprungen_leer"
            elif info["answer_filled"] and not replace:
                status = "übersprungen_gefüllt"
            else:
                status = "senden"
            rows.append({"blatt": name, "stufe": level, "status": status})
    return rows


# --------------------------------------------------------------------------
# Tutor-Runde
# --------------------------------------------------------------------------

def estimate_tokens(text: Optional[str]) -> Optional[int]:
    """Grobe Schätzung der Antwort: rund 4 Zeichen je Token (nur Antworttext)."""
    value = (text or "").strip()
    if not value:
        return None
    return max(1, round(len(value) / 4))


def build_tutor_payload(entry: dict, level: int, tutor_model: str = "") -> dict:
    payload = {
        "stack": {
            "question_id": QUESTION_ID,
            "question_text": entry["question_text"],
            "student_answer": entry["answer"],
            "diagnosis_code": None,
            "diagnosis_source": None,
            "prt_feedback": None,
            "score": None,
            "seed": None,
            "learning_goals": [],
            "math_rules": [],
            "solution_steps": [],
            "final_answer": None,
        },
        "chat_id": None,
        "user_message": None,
        "hint_level": int(level),
        "context_options": dict(entry["context"]),
    }
    if tutor_model:
        payload["model"] = tutor_model
    return payload


def _system_prompt(response: dict) -> Optional[str]:
    for message in (response or {}).get("prompt_messages") or []:
        if isinstance(message, dict) and message.get("role") == "system":
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content
    return None


def split_system_prompt(content: Optional[str], level: int, extra_rules: Optional[dict]) -> Tuple[Optional[str], Optional[str]]:
    """Teilt den beobachteten Systemprompt in Basisanteil (D2) und Stufenanteil (B).

    Stufenabhängig sind: der AKTUELLE-HILFESTUFE-Block, Wortlimit- und
    Diagnosephasen-Regel sowie `TUTOR_EXTRA_RULES` für genau diese Stufe.
    Regeln für `all` bleiben im Basisanteil. Ohne Marker: alles Basis.
    """
    if not content:
        return None, None
    text = str(content)
    level_chunks: List[str] = []
    start = text.find(LEVEL_PROMPT_MARKER)
    if start != -1:
        end = text.find(RULES_PROMPT_MARKER, start)
        end = len(text) if end == -1 else end
        level_chunks.append(text[start:end].rstrip())
        if end < len(text):
            text = text[:start].rstrip() + "\n\n" + text[end:].lstrip("\n")
        else:
            text = text[:start].rstrip()
    level_extra = set((extra_rules or {}).get(str(level), []))
    kept_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- Verwende hoechstens ") and stripped.endswith(" Woerter."):
            level_chunks.append(stripped[2:])
            continue
        if stripped.startswith("- Formuliere in der Diagnosephase genau eine kurze"):
            level_chunks.append(stripped[2:])
            continue
        if level_extra and stripped[2:] in level_extra and stripped.startswith("- "):
            level_chunks.append(stripped[2:])
            continue
        kept_lines.append(line)
    base = "\n".join(kept_lines).strip()
    level_text = "\n".join(level_chunks).strip()
    return (base or None), (level_text or None)


def read_prompt_revision(workbook) -> Optional[str]:
    """Promptrevision aus Übersicht!A1 (leer bzw. alte Kopfzeile '#' = unbekannt)."""
    if "Übersicht" not in workbook.sheetnames:
        return None
    value = workbook["Übersicht"].cell(*OVERVIEW_REVISION_CELL).value
    if value is None:
        return None
    text = str(value).strip()
    if not text or text == OVERVIEW_NUMBER_HEADER:
        return None
    return text


def set_prompt_revision(workbook, revision: Optional[str]) -> bool:
    """Schreibt die beobachtete Promptrevision nach Übersicht!A1.

    Idempotent; eine abweichende Revision in derselben Mappe ist ein Fehler
    (ein Experiment = genau eine Promptrevision). Der Wert stammt aus der
    beobachteten Serverantwort, nicht aus der lokalen Umgebung.
    """
    if not revision or "Übersicht" not in workbook.sheetnames:
        return False
    current = read_prompt_revision(workbook)
    if current == str(revision):
        return False
    if current is not None:
        raise ExperimentError(
            "Promptrevision der Mappe ist " + repr(current)
            + ", Antwort stammt aus " + repr(str(revision))
            + " — neue EXPERIMENT_ID verwenden"
        )
    workbook["Übersicht"].cell(*OVERVIEW_REVISION_CELL, value=str(revision))
    return True


def _find_level_row(ws, level: int) -> Optional[int]:
    for row in range(7, (ws.max_row or 6) + 1):
        value = ws.cell(row=row, column=1).value
        if isinstance(value, (int, float)) and not isinstance(value, bool) and int(value) == level:
            return row
    return None


def _set_tutor_alias(ws, alias: str, sheet_name: str) -> None:
    """E2 nur setzen, wenn leer oder identisch; Abweichung ist ein Fehler (I-06/I-07)."""
    current = ws.cell(row=2, column=5).value
    if current in (None, ""):
        ws.cell(row=2, column=5, value=alias)
    elif str(current) != alias:
        raise ExperimentError(
            "Tutor-Modell von " + sheet_name + " ist " + repr(current)
            + ", Antwort stammt von " + repr(alias)
        )


def _write_base_prompt(ws, sheet_name: str, base: str) -> None:
    title = ws.cell(row=1, column=4)
    if title.value in (None, "", LEGACY_TUTOR_SYSTEMPROMPT_TITLE, TUTOR_SYSTEMPROMPT_TITLE):
        title.value = TUTOR_SYSTEMPROMPT_TITLE
    value = ws.cell(row=2, column=4)
    if value.value in (None, ""):
        value.value = base
    elif value.value != base:
        raise ExperimentError(
            "Basisprompt (D2) von " + sheet_name + " weicht von der beobachteten Konfiguration ab"
        )


# Sitzungsregister: Mappenpfad -> Sicherungskopie. Tutor-, Judge- und Provider-Schritte
# teilen es, damit eine Sitzung genau EINE Sicherung je Mappe erzeugt (I-05).
_SESSION_BACKUPS: Dict[str, str] = {}


def _session_key(workbook_path: Path) -> str:
    return str(Path(workbook_path).resolve())


def session_backup_path(workbook_path: Path) -> Optional[str]:
    return _SESSION_BACKUPS.get(_session_key(workbook_path))


def session_backup(workbook_path: Path, backup_dir: Path, enabled: bool = True) -> Optional[Path]:
    """Genau eine Sicherungskopie je Sitzung und Mappe, vor dem ersten Schreiben."""
    key = _session_key(workbook_path)
    if not enabled or key in _SESSION_BACKUPS:
        return None
    workbook_path = Path(workbook_path)
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = backup_dir / (workbook_path.stem + ".backup-" + stamp + ".xlsx")
    counter = 1
    while target.exists():
        target = backup_dir / (workbook_path.stem + ".backup-" + stamp + "-" + str(counter) + ".xlsx")
        counter += 1
    shutil.copy2(workbook_path, target)
    _SESSION_BACKUPS[key] = str(target)
    return target


MIRROR_FORMULA = "=Übersicht!{column}{row}"
_MIRROR_REF = re.compile(r"^=?Übersicht!([A-Z]{1,3})(\d+)$")


def _resolve_mirror_cell(value, values_ws):
    """Löst eine Spiegelformel `=Übersicht!M<n>` auf; sonst den Wert selbst.

    Ohne Excel-Cache (openpyxl-geschriebene Mappen) liefert data_only=None;
    der Wert steht dann in der referenzierten Übersicht-Zelle. Nicht auflösbare
    Formeln bleiben None — nichts wird geraten.
    """
    if isinstance(value, str) and value.startswith("="):
        match = _MIRROR_REF.match(value.strip())
        if match is None:
            return None
        return values_ws.cell(
            row=int(match.group(2)),
            column=column_index_from_string(match.group(1)),
        ).value
    return value


def apply_human_mirror_formulas(workbook_path: Path, *, make_backup: bool = True) -> dict:
    """Stellt E7/F7 je Rxx-Blatt als Formel auf die Übersicht-Spalten M/N.

    Die menschliche Bewertung wird zentral in der Übersicht (Spalten M/N)
    bzw. in der Summary (Fragebogen) erfasst; E7/F7 spiegeln sie per Formel.
    Vorhandene Literale in E7/F7 wandern nach M/N (Konflikte werden
    ausgewiesen, nicht überschrieben). Stufe 0 (Zeile 7) only; die
    Stufenzeilen 8-11 bleiben direkte Eingaben.
    """
    import openpyxl

    workbook_path = Path(workbook_path)
    if not workbook_path.is_file():
        raise ExperimentError("Arbeitsmappe nicht gefunden: " + str(workbook_path))
    workbook = openpyxl.load_workbook(workbook_path)
    overview = workbook["Übersicht"]
    moved = conflicts = changed = 0
    conflicted = []
    for row in range(2, (overview.max_row or 1) + 1):
        sheet_name = overview.cell(row=row, column=2).value
        if not sheet_name or sheet_name not in workbook.sheetnames:
            continue
        sheet = workbook[sheet_name]
        for column, mirror in ((5, 13), (6, 14)):
            formula = MIRROR_FORMULA.format(column=get_column_letter(mirror), row=row)
            current = sheet.cell(row=7, column=column).value
            overview_value = overview.cell(row=row, column=mirror).value
            if current is None or (isinstance(current, str) and current.startswith("=")):
                if current != formula:
                    sheet.cell(row=7, column=column, value=formula)
                    changed += 1
                continue
            if overview_value is None:
                overview.cell(row=row, column=mirror, value=current)
                sheet.cell(row=7, column=column, value=formula)
                moved += 1
                changed += 1
            elif str(overview_value) != str(current):
                conflicts += 1
                conflicted.append(f"{sheet_name}!{get_column_letter(column)}7")
    if changed:
        session_backup(workbook_path, workbook_path.parent / "backups", make_backup)
        workbook.save(workbook_path)
    return {
        "ok": conflicts == 0,
        "workbook": str(workbook_path),
        "migrated_to_overview": moved,
        "formulas_set": changed - moved,
        "konflikte": conflicts,
        "konfliktzellen": conflicted,
    }


def summary_has_human_ratings(summary_path: Path) -> bool:
    """True, wenn eine Übersichtzeile mit Blattnamen (Spalte B) M oder N gefüllt hat.

    AVG-/Summenzeilen (kein Blattname) zählen nicht als Bewertung; ihre Labels in
    M/Q sind Vorlagentext, keine menschlichen Ratings.
    """
    import openpyxl

    summary_path = Path(summary_path)
    if not summary_path.is_file():
        return False
    summary = openpyxl.load_workbook(summary_path, data_only=True)
    if "Übersicht" not in summary.sheetnames:
        return False
    overview = summary["Übersicht"]
    for row in range(2, (overview.max_row or 1) + 1):
        if not overview.cell(row=row, column=2).value:
            continue
        if (overview.cell(row=row, column=13).value is not None
                or overview.cell(row=row, column=14).value is not None):
            return True
    return False


def import_summary_ratings(directory: Path, summary_path: Optional[Path] = None, *,
                           overwrite: bool = False, make_backup: bool = True) -> dict:
    """Übernimmt die menschlichen Bewertungen (M/N) aus der Summary in die Mappe.

    Die Summary (Fragebogen, Zelle 7.1) ist der Eingabeort des Menschen;
    M/N der Übersicht werden hier mit ihren Werten gefüllt und E7/F7 spiegeln
    sie per Formel. Haupt- und Summarywerte werden zeilenweise über den
    Blattnamen (Spalte B) zugeordnet. Bestehende abweichende Werte sind
    Konflikte und werden nicht still überschrieben (overwrite=True ersetzt
    sie bewusst).
    """
    import openpyxl

    directory = Path(directory)
    summary_path = Path(summary_path) if summary_path else directory / "derived" / "workbook_summary.xlsx"
    if not summary_path.is_file():
        raise ExperimentError(
            "Summary nicht gefunden: " + str(summary_path)
            + " — zuerst die Summary als Fragebogen erzeugen (Zelle 7.1)."
        )
    summary = openpyxl.load_workbook(summary_path, data_only=True)
    if "Übersicht" not in summary.sheetnames:
        raise ExperimentError("Summary enthält kein Blatt 'Übersicht': " + str(summary_path))
    summary_overview = summary["Übersicht"]

    workbook_path = directory / "workbook.xlsx"
    if not workbook_path.is_file():
        raise ExperimentError("Arbeitsmappe nicht gefunden: " + str(workbook_path))
    workbook = openpyxl.load_workbook(workbook_path)
    overview = workbook["Übersicht"]
    rows_by_name = {}
    for row in range(2, (overview.max_row or 1) + 1):
        name = overview.cell(row=row, column=2).value
        if name:
            rows_by_name[str(name).strip()] = row

    imported = kept = conflicts = overwritten = 0
    conflicted = []
    unknown_sheets = []
    for row in range(2, (summary_overview.max_row or 1) + 1):
        name = summary_overview.cell(row=row, column=2).value
        if not name:
            continue
        name = str(name).strip()
        if name not in rows_by_name:
            unknown_sheets.append(name)
            continue
        target_row = rows_by_name[name]
        for column in (13, 14):
            summary_value = summary_overview.cell(row=row, column=column).value
            if summary_value is None or (isinstance(summary_value, str) and not summary_value.strip()):
                continue
            main_value = overview.cell(row=target_row, column=column).value
            if main_value is not None and str(main_value) != str(summary_value):
                if overwrite:
                    overview.cell(row=target_row, column=column, value=summary_value)
                    overwritten += 1
                    continue
                conflicts += 1
                conflicted.append(f"Übersicht!{get_column_letter(column)}{target_row}")
                continue
            if main_value is None:
                overview.cell(row=target_row, column=column, value=summary_value)
                imported += 1
            else:
                kept += 1
    if imported or conflicts or overwritten:
        session_backup(workbook_path, directory / "backups", make_backup)
        workbook.save(workbook_path)
    return {
        "ok": conflicts == 0 and not unknown_sheets,
        "summary": str(summary_path),
        "workbook": str(workbook_path),
        "uebernommen": imported,
        "unveraendert": kept,
        "ueberschrieben": overwritten,
        "konflikte": conflicts,
        "konfliktzellen": conflicted,
        "unbekannte_blaetter": unknown_sheets,
    }


def _append_csv(path: Path, columns: List[str], row: dict) -> None:
    """Hängt eine Logzeile an; `timestamp_utc` wird beim Schreiben gesetzt (Provider-Zuordnung).

    Existiert die Datei, bleibt ihr Kopf maßgeblich: Spalten einer älteren Datei werden
    weiterhin in ihrer Reihenfolge geschrieben, neue Spalten erscheinen nur in neuen Dateien.
    So verschieben sich Werte nie gegenüber dem Kopf.
    """
    row = dict(row)
    if "timestamp_utc" in columns and not row.get("timestamp_utc"):
        row["timestamp_utc"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            header = next(csv.reader(handle, delimiter=";"), None) or columns
        with path.open("a", encoding="utf-8-sig", newline="") as handle:
            csv.writer(handle, delimiter=";").writerow([row.get(column, "") for column in header])
        return
    with path.open("a", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(columns)
        writer.writerow([row.get(column, "") for column in columns])


def _append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _write_tutor_answer(
    workbook_path: Path,
    sheet_name: str,
    level: int,
    response: dict,
    *,
    backup_dir: Path,
    make_backup: bool,
    replace: bool,
) -> dict:
    """Schreibt Antwort, Stufenprompt, Basisprompt, Schätzung und Alias (frisch geladen)."""
    workbook = openpyxl.load_workbook(workbook_path)
    ws = workbook[sheet_name]
    row = _find_level_row(ws, level)
    if row is None:
        raise ExperimentError("Stufenzeile fehlt: " + sheet_name + " Stufe " + str(level))
    current = ws.cell(row=row, column=3).value
    if current not in (None, "") and not replace:
        raise ExperimentError("Antwortzelle gefüllt (kein Ersetzen): " + sheet_name + "-L" + str(level))
    hint = str(response.get("hint") or "").strip()
    extra = ((response.get("configuration") or {}).get("tutor_rules") or {}).get("extra_rules")
    base, level_prompt = split_system_prompt(_system_prompt(response), level, extra)
    if base:
        _write_base_prompt(ws, sheet_name, base)
    if level_prompt:
        ws.cell(row=row, column=2, value=level_prompt)
    ws.cell(row=row, column=3, value=hint)
    ws.cell(row=row, column=4, value=estimate_tokens(hint))
    _refresh_token_header(ws)
    alias = response.get("model")
    if alias:
        _set_tutor_alias(ws, str(alias), sheet_name)
    # Beobachtete Promptrevision in Übersicht!A1 (einmal je Mappe).
    set_prompt_revision(workbook, response.get("prompt_revision"))
    session_backup(workbook_path, backup_dir, make_backup)
    workbook.save(workbook_path)
    return {"zeile": row, "model": alias}


def run_tutor_round(
    directory: Path,
    *,
    base_url: str,
    execute_live: bool,
    confirm_isolated_tutor: bool,
    levels: Optional[Sequence[int]] = None,
    sheets: Optional[Sequence[str]] = None,
    limit: Optional[int] = None,
    replace: bool = False,
    make_backup: bool = True,
    timeout: float = 420.0,
    post: Optional[PostFn] = None,
    get: Optional[GetFn] = None,
    progress: Optional[Callable[[dict], None]] = None,
) -> dict:
    """Tutor-Runde: POST /api/tutor/start je Blatt × Stufe, sequentiell.

    Ohne `execute_live` und ohne `confirm_isolated_tutor` wird nichts gesendet.
    429 und Transportfehler brechen ab; nach MAX_CONSECUTIVE_ERRORS Fehlern in
    Folge ebenfalls. Erfolgreiche Antworten gehen in `tutor_responses.jsonl`.
    """
    if not execute_live:
        raise ExperimentError("Tutor-Runde ohne execute_live=True nicht erlaubt")
    if not confirm_isolated_tutor:
        raise ExperimentError(
            "Live erfordert CONFIRM_ISOLATED_TUTOR=True (Tutor mit eigener Datenbank; I-17)"
        )
    directory = Path(directory)
    manifest = load_manifest(directory)
    workbook_path = directory / "workbook.xlsx"
    selected_levels = normalize_levels(levels if levels is not None else manifest.selection.levels)
    if not set(selected_levels) <= set(manifest.selection.levels):
        raise ExperimentError("Stufen müssen Teilmenge der Experimentauswahl sein")
    workbook = openpyxl.load_workbook(workbook_path)
    sheets_data = read_sheets(workbook)
    selected = _resolve_selection(sheets_data, sheets or manifest.selection.sheets)
    if not set(selected) <= set(manifest.selection.sheets):
        raise ExperimentError("Blätter müssen Teilmenge der Experimentauswahl sein")
    plan = [row for row in plan_tutor_rows(sheets_data, selected, selected_levels, replace)
            if row["status"] == "senden"]
    missing = [row for row in plan_tutor_rows(sheets_data, selected, selected_levels, replace)
               if row["status"] == "fehlende_stufenzeile"]
    if missing:
        raise ExperimentError("Fehlende Stufenzeilen: " + ", ".join(
            row["blatt"] + "-L" + str(row["stufe"]) for row in missing))
    if limit is not None:
        plan = plan[:limit]

    # Preflight: Health-Identität, Drift gegen das Manifest.
    status, body, error = (get or _default_get)(base_url.rstrip("/") + "/health", timeout)
    if status != 200 or not isinstance(body, dict) or not body.get("config_sha256"):
        raise ExperimentError("Tutor nicht erreichbar oder ohne config_sha256 (HTTP " + repr(status) + ")")
    if manifest.observed.config_sha256 and manifest.observed.config_sha256 != body["config_sha256"]:
        raise ExperimentError(
            "Konfigurationsdrift: Experiment erwartet " + manifest.observed.config_sha256
            + ", Server meldet " + body["config_sha256"] + " — neue EXPERIMENT_ID verwenden"
        )
    # Die Promptrevision steckt nicht im Konfigurationshash und wird deshalb
    # getrennt gegen das Manifest geprüft (sonst bliebe ein Textwechsel unsichtbar).
    health_revision = body.get("prompt_revision")
    if (manifest.observed.prompt_revision and health_revision
            and manifest.observed.prompt_revision != health_revision):
        raise ExperimentError(
            "Promptrevisionsdrift: Experiment erwartet "
            + repr(manifest.observed.prompt_revision) + ", Server meldet "
            + repr(health_revision) + " — neue EXPERIMENT_ID verwenden"
        )
    if manifest.observed.config_sha256 is None:
        manifest.observed.config_sha256 = body["config_sha256"]
        manifest.observed.hint_policy = body.get("hint_policy")
        write_manifest(directory, manifest)
    if manifest.observed.prompt_revision is None and health_revision:
        manifest.observed.prompt_revision = str(health_revision)
        write_manifest(directory, manifest)

    post = post or _default_post
    url = base_url.rstrip("/") + "/api/tutor/start"
    batch_start_utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    backup_dir = directory / "backups"
    summary = {"batch_start_utc": batch_start_utc, "geplant": len(plan), "geschrieben": 0, "fehler": 0, "übersprungen": 0,
               "abbruch": None, "config_sha256": manifest.observed.config_sha256,
               "tutor_modell": manifest.observed.tutor_model,
               "prompt_revision": manifest.observed.prompt_revision}
    consecutive = 0
    log_path = directory / TUTOR_LOG
    responses_path = directory / "tutor_responses.jsonl"
    requested_model = manifest.requested.tutor_model or None

    for item in plan:
        sheet_name, level = item["blatt"], item["stufe"]
        payload = build_tutor_payload(sheets_data[sheet_name], level, requested_model or "")
        label = {"blatt": sheet_name, "hilfestufe": level, "model_requested": requested_model or ""}
        sent_utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        status, body, error = post(url, payload, timeout)
        received_utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        if status is None:
            _append_csv(log_path, TUTOR_LOG_COLUMNS, {**label, "outcome": "transport_" + str(error),
                                                       "fehler": str(error)})
            summary["abbruch"] = "transport"
            break
        if status == 429:
            _append_csv(log_path, TUTOR_LOG_COLUMNS, {**label, "outcome": "rate_limited",
                                                       "http_status": 429})
            summary["abbruch"] = "rate_limited"
            break
        if status != 200 or not isinstance(body, dict) or not str(body.get("hint") or "").strip():
            consecutive += 1
            summary["fehler"] += 1
            _append_csv(log_path, TUTOR_LOG_COLUMNS, {
                **label, "outcome": "error", "http_status": status,
                "fehler": "HTTP " + str(status) if status != 200 else "leere Antwort"})
            if consecutive >= MAX_CONSECUTIVE_ERRORS:
                summary["abbruch"] = "consecutive_errors"
                break
            continue
        if body.get("config_sha256") != manifest.observed.config_sha256:
            _append_csv(log_path, TUTOR_LOG_COLUMNS, {**label, "outcome": "config_drift",
                                                       "config_sha256": body.get("config_sha256") or ""})
            summary["abbruch"] = "config_drift"
            break
        observed_revision = body.get("prompt_revision")
        if manifest.observed.prompt_revision is None and observed_revision:
            manifest.observed.prompt_revision = str(observed_revision)
            write_manifest(directory, manifest)
        if (manifest.observed.prompt_revision and observed_revision
                and str(observed_revision) != manifest.observed.prompt_revision):
            _append_csv(log_path, TUTOR_LOG_COLUMNS, {**label, "outcome": "prompt_revision_drift",
                                                       "fehler": "prompt_revision " + str(observed_revision)})
            summary["abbruch"] = "prompt_revision_drift"
            break
        observed_model = body.get("model")
        if manifest.observed.tutor_model is None and observed_model:
            manifest.observed.tutor_model = str(observed_model)
            write_manifest(directory, manifest)
        if manifest.observed.tutor_model and observed_model != manifest.observed.tutor_model:
            _append_csv(log_path, TUTOR_LOG_COLUMNS, {**label, "outcome": "alias_conflict",
                                                       "model_returned": str(observed_model or "")})
            summary["abbruch"] = "alias_conflict"
            break
        try:
            written = _write_tutor_answer(
                workbook_path, sheet_name, level, body,
                backup_dir=backup_dir,
                make_backup=make_backup, replace=replace,
            )
        except ExperimentError as error:
            _append_csv(log_path, TUTOR_LOG_COLUMNS, {**label, "outcome": "write_error",
                                                       "fehler": str(error)[:300]})
            summary["abbruch"] = "write_error"
            break
        consecutive = 0
        summary["geschrieben"] += 1
        hint = str(body["hint"]).strip()
        _append_csv(log_path, TUTOR_LOG_COLUMNS, {
            **label, "timestamp_utc": received_utc, "sent_utc": sent_utc, "outcome": "written",
            "model_returned": str(observed_model or ""),
            "chat_id": body.get("chat_id") or "", "config_sha256": body.get("config_sha256") or "",
            "antwort_sha256": _sha256_text(hint), "http_status": 200,
        })
        _append_jsonl(responses_path, {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "blatt": sheet_name,
            "hilfestufe": level,
            "zeile": written["zeile"],
            "model_requested": requested_model,
            "model_returned": observed_model,
            "hint_sha256": _sha256_text(hint),
            "tokens_estimated_answer": estimate_tokens(hint),
            "tokens_measured_total": None,
            "response": body,
        })
        if progress:
            progress({"blatt": sheet_name, "stufe": level, "outcome": "written",
                      "zeile": written["zeile"], "hint": hint})

    summary["prompt_revision"] = manifest.observed.prompt_revision
    summary["backup"] = session_backup_path(workbook_path)
    summary["übersprungen"] = sum(1 for row in plan_tutor_rows(sheets_data, selected, selected_levels, replace)
                                  if row["status"] != "senden")
    summary["tutor_modell"] = manifest.observed.tutor_model
    return summary


def _default_get(url: str, timeout: float) -> Tuple[Optional[int], Optional[dict], Optional[str]]:
    import requests

    try:
        response = requests.get(url, timeout=timeout, verify=True, allow_redirects=False)
    except requests.Timeout:
        return None, None, "timeout"
    except requests.RequestException:
        return None, None, "request"
    try:
        body = response.json()
    except ValueError:
        body = None
    return response.status_code, body, None


def _default_post(url: str, payload: dict, timeout: float) -> Tuple[Optional[int], Optional[dict], Optional[str]]:
    import requests

    try:
        response = requests.post(url, json=payload, timeout=timeout, verify=True, allow_redirects=False)
    except requests.Timeout:
        return None, None, "timeout"
    except requests.ConnectionError:
        return None, None, "connection"
    except requests.RequestException:
        return None, None, "request"
    try:
        body = response.json()
    except ValueError:
        body = None
    return response.status_code, body, None


# --------------------------------------------------------------------------
# Judge-Runde (Wrapper um evaluation.manual_judge)
# --------------------------------------------------------------------------

def run_judge_round(
    directory: Path,
    *,
    base_url: str,
    execute_live: bool,
    judge_model: str = "",
    limit: Optional[int] = None,
    overwrite: bool = False,
    make_backup: bool = True,
    timeout: float = 420.0,
    transport=None,
    skip_review_ids: Optional[set] = None,
) -> dict:
    """Judge-Runde über die bestehende manuelle-Skala-Bibliothek.

    Offline (execute_live=False) ist das reine Lesen: keine Mappenänderung.
    Live: Konfigurationsdrift gegen das Manifest blockiert vor jedem Schreiben.
    """
    directory = Path(directory)
    manifest = load_manifest(directory)
    workbook_path = directory / "workbook.xlsx"
    key = _session_key(workbook_path)
    batch_start_utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    result = run_judge(
        workbook_path=workbook_path,
        task_path=Path(manifest.task.path),
        hypotheses_path=Path(manifest.hypotheses.path),
        base_url=base_url,
        limit=limit,
        overwrite=overwrite,
        make_backup=make_backup and key not in _SESSION_BACKUPS,
        execute_live=execute_live,
        timeout=timeout,
        transport=transport,
        log_path=directory / JUDGE_LOG,
        skip_review_ids=skip_review_ids,
        judge_model=judge_model or None,
        backup_dir=directory / "backups",
        expected_config_sha256=manifest.observed.config_sha256,
        expected_prompt_revision=manifest.observed.prompt_revision,
    )
    if result.get("backup"):
        _SESSION_BACKUPS[key] = result["backup"]
    result["batch_start_utc"] = batch_start_utc
    if execute_live and manifest.observed.config_sha256 is None and result.get("config_sha256"):
        manifest.observed.config_sha256 = result["config_sha256"]
        manifest.observed.manual_judge_rule_id = result.get("judge_rule")
        manifest.observed.judge_model_configured = result.get("judge_model_configured")
        write_manifest(directory, manifest)
    # Beobachtete Rubrik-/Promptrevision (Serverquelle); fehlt sie, bleibt sie unbekannt.
    judge_revision = result.get("prompt_revision")
    if execute_live and judge_revision:
        if (manifest.observed.prompt_revision is not None
                and manifest.observed.prompt_revision != str(judge_revision)):
            raise ExperimentError(
                "Promptrevisionsdrift (Judge): Experiment erwartet "
                + repr(manifest.observed.prompt_revision) + ", Server meldet "
                + repr(str(judge_revision)) + " — neue EXPERIMENT_ID verwenden"
            )
        if manifest.observed.prompt_revision is None:
            manifest.observed.prompt_revision = str(judge_revision)
            write_manifest(directory, manifest)
    return result


def preflight_judge(base_url: str, timeout: float = 30.0, transport=None) -> dict:
    """Geschützte Judge-Konfiguration lesen und prüfen (Anzeige im Notebook, keine Schreibzugriffe)."""
    dispatch = transport or _request_transport
    status, body, _error, detail = dispatch(
        "GET", base_url.rstrip("/") + "/api/evaluation/config", None, timeout
    )
    if status != 200 or not isinstance(body, dict):
        raise ExperimentError(
            "Geschützte Konfiguration nicht lesbar (HTTP " + repr(status) + "): " + (detail or "")
        )
    max_tokens = (body.get("judge_parameters") or {}).get("max_tokens")
    return {
        "config_sha256": body.get("config_sha256"),
        "manual_judge_rule_id": body.get("manual_judge_rule_id"),
        # Rubriktextrevision; die Rubrik-ID allein belegt den Wortlaut nicht.
        "prompt_revision": body.get("prompt_revision"),
        "judge_model_configured": body.get("judge_model"),
        "judge_max_tokens": max_tokens,
        "max_tokens_ok": isinstance(max_tokens, int) and max_tokens >= MIN_JUDGE_MAX_TOKENS,
        "tutor_model": ((body.get("configuration") or {}).get("generation") or {}).get("model"),
    }


# --------------------------------------------------------------------------
# Provider-Abgleich (nur Bericht in CSV; keine Schreibvorgänge in die Mappe, I-10)
# --------------------------------------------------------------------------

PROVIDER_LOGS_PATH = "/manage/logs"
PROVIDER_MAX_RANGE_HOURS = 24
PROVIDER_MATCH_WINDOW_SECONDS = 2.0  # Toleranz um das Intervall [Sendezeit, Empfangszeit]
PROVIDER_MAX_PAGES = 20


def provider_settings() -> Tuple[Optional[str], Optional[str], str]:
    """(URL, Token, Herkunft) aus Umgebung oder code/.env; Token nie ausgegeben."""
    values: Dict[str, Tuple[str, str]] = {}
    env_file = CODE_DIR / ".env"
    file_values: Dict[str, str] = {}
    if env_file.exists():
        try:
            from dotenv import dotenv_values

            file_values = {key: value for key, value in dotenv_values(env_file).items() if value}
        except ImportError:
            file_values = {}
    for key in ("PROVIDER_MANAGEMENT_API_URL", "PROVIDER_MANAGEMENT_API_TOKEN"):
        env_value = os.getenv(key, "").strip()
        if env_value:
            values[key] = (env_value, "Umgebung")
        elif file_values.get(key, "").strip():
            values[key] = (file_values[key].strip(), "code/.env")
    missing = [key for key in ("PROVIDER_MANAGEMENT_API_URL", "PROVIDER_MANAGEMENT_API_TOKEN") if key not in values]
    if missing:
        return None, None, "fehlende Konfiguration: " + ", ".join(missing)
    url = values["PROVIDER_MANAGEMENT_API_URL"][0].rstrip("/")
    if not url.startswith("https://"):
        return None, None, "PROVIDER_MANAGEMENT_API_URL muss https verwenden"
    return url, values["PROVIDER_MANAGEMENT_API_TOKEN"][0], "Quelle: " + ", ".join(
        sorted({source for _value, source in values.values()}))


PROVIDER_ALIASES_VAR = "PROVIDER_MODEL_ALIASES"


def _env_or_dotenv(key: str) -> str:
    """Wert einer optionalen Variable aus Umgebung oder code/.env (Umgebung gewinnt)."""
    env_value = os.getenv(key, "").strip()
    if env_value:
        return env_value
    env_file = CODE_DIR / ".env"
    if env_file.exists():
        try:
            from dotenv import dotenv_values

            value = dotenv_values(env_file).get(key, "")
        except ImportError:
            value = ""
        if value and str(value).strip():
            return str(value).strip()
    return ""


def provider_model_aliases() -> Dict[str, str]:
    """Explizite Namenpaare Alias -> Provider-Modellname für dasselbe Modell.

    Quelle: Umgebung oder code/.env, Variable `PROVIDER_MODEL_ALIASES`; mehrere Paare
    durch Komma/Semikolon getrennt, z. B. `qwen-4-35b:latest=qwen4-35b-a3b`. Tutor- und
    Judge-Log führen den Alias (`model_returned`/`judge_model`), die Management-API
    dagegen den internen Providernamen; ohne Paar bleibt der Modellvergleich auf
    gleiche Namen und den als bedeutungslos normalisierten Ollama-Standardtag
    `:latest` beschränkt. Falsch gebaute Paare schlagen fehl, statt still ignoriert
    zu werden.
    """
    raw = _env_or_dotenv(PROVIDER_ALIASES_VAR)
    if not raw:
        return {}
    aliases: Dict[str, str] = {}
    for part in re.split(r"[;,]", raw):
        entry = part.strip()
        if not entry:
            continue
        if "=" not in entry:
            raise ExperimentError(
                PROVIDER_ALIASES_VAR + " erwartet Paare 'Alias=ProviderModell', gefunden: "
                + repr(entry)
            )
        alias, provider_model = (side.strip() for side in entry.split("=", 1))
        if not alias or not provider_model:
            raise ExperimentError(
                PROVIDER_ALIASES_VAR + ": leere Seite im Paar " + repr(entry)
            )
        aliases[alias] = provider_model
    return aliases


_LATEST_TAG = re.compile(r":latest$", re.IGNORECASE)


def _model_without_latest_tag(name: str) -> str:
    """Entfernt den bedeutungslosen Ollama-Standardtag `:latest` (grob uncasing)."""
    return _LATEST_TAG.sub("", str(name or "").strip())


def _models_equivalent(attempt_model: str, record_model: str,
                       aliases: Optional[Dict[str, str]] = None) -> bool:
    """Gleiche Namen, nur `:latest`-Tag unterschiedlich oder explizit deklariertes Alias-Paar.

    Der Tag-Normalisierung wird bewusst nur `:latest` unterzogen (Ollama-Standardtag,
    ohne Modellbedeutung); beliebige Tags wie `qwen3.6:27b` bleiben unterscheidbar.
    """
    attempt = str(attempt_model or "").strip()
    record = str(record_model or "").strip()
    if not attempt or not record:
        return False
    if attempt == record:
        return True
    if _model_without_latest_tag(attempt) == _model_without_latest_tag(record):
        return True
    if not aliases:
        return False
    for attempt_name, record_name in (
        (attempt, record),
        (_model_without_latest_tag(attempt), _model_without_latest_tag(record)),
    ):
        if aliases.get(record_name) == attempt_name or aliases.get(attempt_name) == record_name:
            return True
    return False


def parse_provider_range(range_text: str) -> timedelta:
    match = re.fullmatch(r"(\d+)(m|h)", str(range_text).strip())
    if not match:
        raise ExperimentError("PROVIDER_LOG_RANGE muss wie '90m' oder '24h' aufgebaut sein")
    amount = int(match.group(1))
    span = timedelta(minutes=amount) if match.group(2) == "m" else timedelta(hours=amount)
    if span <= timedelta(0) or span > timedelta(hours=PROVIDER_MAX_RANGE_HOURS):
        raise ExperimentError("PROVIDER_LOG_RANGE zwischen 1 Minute und 24 Stunden")
    return span


_ISO_TIMESTAMP = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?\s*(Z|[+-]\d{2}:?\d{2})?$"
)


def _parse_provider_timestamp(raw) -> Optional[datetime]:
    """ISO-Zeitstempel der Provider-API als UTC-Datetime, sonst None.

    Python 3.10 akzeptiert Sekundenbruchteile nur mit 3 oder 6 Stellen; APIs kürzen
    jedoch abschließende Nullen (z. B. `.4Z`). Der Bruchteil wird deshalb auf
    Mikrosekunden normiert. Fehlt die Zeitzone, gilt UTC.
    """
    text = str(raw or "").strip()
    match = _ISO_TIMESTAMP.fullmatch(text)
    if not match:
        return None
    date_part, time_part, fraction, zone = match.groups()
    micro = int((fraction or "0")[:6].ljust(6, "0"))
    if zone in (None, "Z"):
        offset = "+00:00"
    elif ":" in zone:
        offset = zone
    else:
        offset = zone[:3] + ":" + zone[3:]
    try:
        stamp = datetime.fromisoformat(date_part + "T" + time_part + offset)
    except ValueError:
        return None
    stamp = stamp.replace(microsecond=micro)
    return stamp.astimezone(timezone.utc)


def fetch_provider_attempts(base_url: str, token: str, range_text: str, timeout: float = 60.0) -> List[dict]:
    """GET /manage/logs, paginiert. Liefert flache Versuchsliste."""
    import requests

    parse_provider_range(range_text)
    params = {"range": range_text, "page": 1, "limit": 100}
    attempts: List[dict] = []
    for _page in range(1, PROVIDER_MAX_PAGES + 1):
        response = requests.get(
            base_url + PROVIDER_LOGS_PATH, params=params,
            headers={"Authorization": "Bearer " + token},
            timeout=timeout, verify=True, allow_redirects=False,
        )
        if response.status_code != 200:
            raise ExperimentError("Provider-Management-API nicht lesbar (HTTP " + str(response.status_code) + ")")
        try:
            body = response.json()
        except ValueError as error:
            raise ExperimentError("Provider-Management-API: ungültige JSON-Antwort") from error
        rows = body.get("rows")
        if not isinstance(rows, list):
            raise ExperimentError("Provider-Management-API: Antwort ohne rows")
        for trace in rows:
            if not isinstance(trace, dict):
                continue
            for attempt in trace.get("attempts") or []:
                if not isinstance(attempt, dict):
                    continue
                raw_stamp = attempt.get("timestamp")
                stamp = _parse_provider_timestamp(raw_stamp)
                tokens = attempt.get("tokens")
                cost = attempt.get("cost")
                attempts.append({
                    "request_id": str(trace.get("request_id") or ""),
                    # Unlesbare Zeitstempel bleiben im Ergebnis (Status `zeitstempel_unlesbar`),
                    # damit kein Versuch unbemerkt verloren geht.
                    "time_utc": stamp.isoformat() if stamp else str(raw_stamp or ""),
                    "_ts": stamp,
                    "status": attempt.get("status"),
                    "model": attempt.get("model") or "",
                    "provider": attempt.get("provider") or "",
                    "usage_tok": tokens if isinstance(tokens, int) and not isinstance(tokens, bool) else None,
                    "cost_eur": cost if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None,
                })
        if not body.get("has_more"):
            return attempts
        params["page"] += 1
    raise ExperimentError("Provider-Management-API: mehr als " + str(PROVIDER_MAX_PAGES) + " Seiten")


PROVIDER_SOURCES: Dict[str, dict] = {
    # Tutor-Batch: je Zeile ein Tutor-Request; Modell = beobachteter Generatoralias.
    # Nur diese Quelle schreibt die gemessenen Tokens in Spalte D der Mappe.
    "tutor": {
        "log": TUTOR_LOG,
        "blatt": "blatt",
        "stufe": "hilfestufe",
        "model": "model_returned",
        "antwort_hash": "antwort_sha256",
        "writes_workbook": True,
    },
    # Judge-Batch: je Zeile ein Judge-Request; Modell = beobachteter Judge-Alias.
    # Nur CSV-Zuordnung; die Judge-Spalten der Mappe bleiben unverändert.
    "judge": {
        "log": JUDGE_LOG,
        "blatt": "sheet",
        "stufe": "level",
        "model": "judge_model",
        "antwort_hash": None,
        "writes_workbook": False,
    },
}
PROVIDER_CSV_COLUMNS = [
    "quelle", "time_utc", "status", "model", "provider", "usage_tok", "cost_eur", "request_id",
    "matched_blatt", "matched_stufe", "matched_outcome", "matched_model", "model_abgleich",
    "excel_status",
]


def _sha256_hint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _aware_utc(text: str) -> Optional[datetime]:
    try:
        stamp = datetime.fromisoformat(str(text or ""))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def read_provider_source_log(directory: Path, source: str) -> List[dict]:
    """Liest die 'written'-Zeilen des Batch-Logs (CSV) als normalisierte Datensätze.

    `ts` ist der Empfangszeitpunkt, `sent` die Sendezeit (fehlt in Altdateien: None).
    Zeilen ohne lesbaren Empfangszeitstempel werden nicht übernommen.
    """
    spec = PROVIDER_SOURCES[source]
    path = Path(directory) / spec["log"]
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        raw_rows = list(csv.DictReader(handle, delimiter=";"))
    records = []
    for raw in raw_rows:
        if raw.get("outcome") != "written":
            continue
        received = _aware_utc(raw.get("timestamp_utc"))
        if received is None:
            continue
        sent = _aware_utc(raw.get("sent_utc")) if raw.get("sent_utc") else None
        records.append({
            "ts": received,
            "sent": sent,
            "blatt": str(raw.get(spec["blatt"]) or ""),
            "stufe": str(raw.get(spec["stufe"]) or ""),
            "model": str(raw.get(spec["model"]) or "").strip(),
            "antwort_sha256": str(raw.get(spec["antwort_hash"]) or "") if spec["antwort_hash"] else "",
        })
    return records


def _assign_attempts(usable: List[dict], records: List[dict],
                     aliases: Optional[Dict[str, str]] = None) -> Dict[int, int]:
    """Eindeutige Paarbildung Versuch -> Logzeile (kleinste Abweichung zur Empfangszeit zuerst).

    Beobachtet 2026-12-10 (arkane, Qwen4): der Versuchsstempel des Providers liegt
    systematisch ~0,3 s nach der Empfangszeit der Anfrage — nicht in der Intervallmitte.
    Die frühere Mitte-Heuristik verschob die Paarbildung bei kurzen Anfragen deshalb
    systematisch auf die Nachbarzeile (erste Zeile leer, letzter Versuch unbenutzt).
    Der Versuchsstempel muss weiterhin im Intervall [Sendezeit − W, Empfangszeit + W]
    liegen; der Anker wählt nur unter den Kandidaten im Fenster.
    """
    window = timedelta(seconds=PROVIDER_MATCH_WINDOW_SECONDS)
    candidates = []
    for a_index, row in enumerate(usable):
        stamp = row.get("_ts")
        if stamp is None:
            continue
        for r_index, record in enumerate(records):
            low = (record.get("sent") or record["ts"]) - window
            high = record["ts"] + window
            if not low <= stamp <= high:
                continue
            if row["model"] and record["model"] and not _models_equivalent(
                    row["model"], record["model"], aliases):
                continue
            candidates.append((abs((stamp - record["ts"]).total_seconds()), a_index, r_index))
    candidates.sort()
    assigned: Dict[int, int] = {}
    used_records: set = set()
    for _distance, a_index, r_index in candidates:
        if a_index in assigned or r_index in used_records:
            continue
        assigned[a_index] = r_index
        used_records.add(r_index)
    return assigned


def usable_attempts(attempts: List[dict]) -> List[dict]:
    return [row for row in attempts if row.get("status") == 200 and row.get("usage_tok") is not None]


def match_provider_attempts(attempts: List[dict], records: List[dict],
                            aliases: Optional[Dict[str, str]] = None) -> List[dict]:
    """Ordnet Status-200-Versuche mit Tokenwert den Batch-Logzeilen zu.

    Der Versuchszeitstempel des Providers muss im Intervall
    [Sendezeit − W, Empfangszeit + W] liegen (W = PROVIDER_MATCH_WINDOW_SECONDS).
    Ohne Sendezeit (Altdateien) gilt [Empfang − W, Empfang + W]. Die Paarbildung ist
    global und eindeutig, geordnet nach kleinster Abweichung zur Empfangszeit
    (siehe `_assign_attempts`). Modelle müssen übereinstimmen,
    sofern beide angegeben sind; ein Paar aus der expliziten Alias-Liste
    (`provider_model_aliases`) gilt ebenfalls als zusammenpassend und wird als
    `model_abgleich='alias'` berichtet. Versuche mit unlesbarem Zeitstempel bleiben als
    `zeitstempel_unlesbar` sichtbar.
    """
    usable = usable_attempts(attempts)
    assigned = _assign_attempts(usable, records, aliases)
    result = []
    for a_index, row in enumerate(usable):
        out = {key: row.get(key) for key in PROVIDER_CSV_COLUMNS if key in row}
        out.update({"matched_blatt": "", "matched_stufe": "", "matched_outcome": "",
                    "model_abgleich": "", "matched_model": "", "excel_status": "",
                    "_antwort_sha256": ""})
        if row.get("_ts") is None:
            out["model_abgleich"] = "zeitstempel_unlesbar"
        elif a_index not in assigned:
            out["model_abgleich"] = "nicht_zugeordnet"
        else:
            record = records[assigned[a_index]]
            if not row["model"] or not record["model"]:
                out["model_abgleich"] = "unbekannt"
            elif _models_equivalent(row["model"], record["model"]):
                out["model_abgleich"] = "ok"
            else:
                # Nur über die explizite Alias-Liste zugeordnet; beide Namen stehen im Bericht.
                out["model_abgleich"] = "alias"
            out.update({
                "matched_blatt": record["blatt"],
                "matched_stufe": record["stufe"],
                "matched_outcome": "written",
                "matched_model": record["model"],
                "_antwort_sha256": record.get("antwort_sha256", ""),
            })
        result.append(out)
    return result


def unmatched_records(attempts: List[dict], records: List[dict],
                      aliases: Optional[Dict[str, str]] = None) -> List[dict]:
    """Logzeilen ohne Zuordnung, mit der kleinsten Abweichung zu einem Versuch (Diagnose).

    `naechste_abweichung_s` zeigt, wie weit der nächste Versuch entfernt ist. Ein Wert
    deutlich über dem Fenster heißt: der Provider hat diese Anfrage (noch) nicht geliefert.
    """
    usable = usable_attempts(attempts)
    assigned = _assign_attempts(usable, records, aliases)
    used = set(assigned.values())
    result = []
    for r_index, record in enumerate(records):
        if r_index in used:
            continue
        best = None
        for row in usable:
            if row.get("_ts") is None:
                continue
            delta = (row["_ts"] - record["ts"]).total_seconds()
            if best is None or abs(delta) < abs(best):
                best = delta
        result.append({
            "blatt": record["blatt"],
            "stufe": record["stufe"],
            "gesendet_utc": record["sent"].isoformat() if record.get("sent") else "",
            "empfangen_utc": record["ts"].isoformat(),
            "naechste_abweichung_s": None if best is None else round(best, 2),
        })
    return result


def _pending_count(attempts: List[dict], records: List[dict],
                   aliases: Optional[Dict[str, str]] = None) -> int:
    return len(unmatched_records(attempts, records, aliases))


def transfer_tokens_to_workbook(
    directory: Path, rows: List[dict], *, make_backup: bool = True
) -> List[dict]:
    """Schreibt Tokens und EUR zugeordneter Tutor-Anfragen in Spalte D (überschreibt die Schätzung).

    Nur Zeilen mit vorhandener Tutorantwort und passendem Antworthash werden
    übertragen. Der Antworthash verhindert, dass eine veraltete Log-Zeile (z. B.
    nach einem Ersetzen der Antwort) einen falschen Messwert erhält.
    """
    workbook_path = Path(directory) / "workbook.xlsx"
    matched = [row for row in rows if row["matched_blatt"]]
    if not matched:
        return rows
    workbook = openpyxl.load_workbook(workbook_path)
    touched: set = set()
    for row in matched:
        name = row["matched_blatt"]
        if name not in workbook.sheetnames:
            row["excel_status"] = "blatt_fehlt"
            continue
        ws = workbook[name]
        try:
            level = int(row["matched_stufe"])
        except ValueError:
            row["excel_status"] = "stufe_ungültig"
            continue
        level_row = _find_level_row(ws, level)
        if level_row is None:
            row["excel_status"] = "stufenzeile_fehlt"
            continue
        answer = ws.cell(row=level_row, column=3).value
        if answer is None or not str(answer).strip():
            row["excel_status"] = "keine_antwort"
            continue
        expected = row.get("_antwort_sha256") or ""
        if not expected:
            row["excel_status"] = "ohne_antworthash"
            continue
        if _sha256_hint(str(answer).strip()) != expected:
            row["excel_status"] = "antwort_geaendert"
            continue
        cost = row.get("cost_eur")
        ws.cell(row=level_row, column=4,
                value=format_measured_tokens(int(row["usage_tok"]),
                                             float(cost) if cost not in (None, "") else None))
        row["excel_status"] = "in_excel_geschrieben"
        touched.add(name)
    if touched:
        session_backup(workbook_path, Path(directory) / "backups", make_backup)
        for name in touched:
            _refresh_token_header(workbook[name])
        try:
            workbook.save(workbook_path)
        except PermissionError as error:
            raise ExperimentError(
                "Mappe ist geöffnet (vermutlich in Excel) — Datei schließen und Abgleich erneut ausführen"
            ) from error
    return rows


def _write_provider_log(directory: Path, source: str, rows: List[dict]) -> Path:
    """Eine gemeinsame Datei `provider_usage_log.csv`; je Quelle werden alte Zeilen ersetzt."""
    path = Path(directory) / PROVIDER_LOG
    kept: List[dict] = []
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            kept = [row for row in csv.DictReader(handle, delimiter=";") if row.get("quelle") != source]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PROVIDER_CSV_COLUMNS, extrasaction="ignore", delimiter=";")
        writer.writeheader()
        for row in kept:
            writer.writerow(row)
        for row in rows:
            writer.writerow({"quelle": source, **{
                key: ("" if row.get(key) is None else row.get(key)) for key in PROVIDER_CSV_COLUMNS
                if key != "quelle"}})
    return path


def _batch_pending(attempts: List[dict], records: List[dict], since: Optional[datetime],
                   aliases: Optional[Dict[str, str]] = None) -> List[dict]:
    """Offene Anfragen des aktuellen Batches (Empfang ab Batch-Start)."""
    window = timedelta(seconds=PROVIDER_MATCH_WINDOW_SECONDS)
    pending = unmatched_records(attempts, records, aliases)
    if since is None:
        return pending
    return [item for item in pending
            if datetime.fromisoformat(item["empfangen_utc"]) >= since - window]


def run_provider_transfer(
    directory: Path,
    *,
    source: str,
    execute_live: bool,
    provider_range: str = "24h",
    timeout: float = 60.0,
    since_utc: Optional[str] = None,
    wait_seconds: float = 0.0,
    poll_seconds: float = 30.0,
    make_backup: bool = True,
    fetch: Optional[Callable[[str, str, str, float], List[dict]]] = None,
    sleep: Callable[[float], None] = None,
) -> dict:
    """Provider-Abgleich für einen Batch (`source` = 'tutor' oder 'judge').

    Die Management-API liefert Versuche verzögert. Deshalb wird bis zu `wait_seconds`
    erneut abgefragt (alle `poll_seconds`), solange Anfragen des Batches (Empfang ab
    `since_utc`) noch ohne Zuordnung sind. Erst danach wird die Mappe einmal geschrieben.
    Ohne Wartezeit wird genau einmal abgefragt.

    Tutor: gemessene Tokens und EUR überschreiben Spalte D der zugeordneten Zeilen.
    Judge: nur Zuordnung in `provider_usage_log.csv`. Weicht der interne Provider-
    Modellname vom Alias der Logzeile ab, wird das Paar nur über die explizite
    Alias-Liste `PROVIDER_MODEL_ALIASES` (Umgebung/code/.env) zugeordnet.
    """
    if source not in PROVIDER_SOURCES:
        raise ExperimentError("Unbekannte Abgleichsquelle: " + repr(source))
    if not execute_live:
        raise ExperimentError("Provider-Abgleich nur im Live-Modus (execute_live=True)")
    url, token, credential_source = provider_settings()
    if url is None:
        raise ExperimentError("Provider-Abgleich nicht möglich: " + credential_source)
    aliases = provider_model_aliases()
    directory = Path(directory)
    since = _aware_utc(since_utc) if since_utc else None
    fetcher = fetch or fetch_provider_attempts
    sleeper = sleep or time.sleep
    records = read_provider_source_log(directory, source)

    waited = 0.0
    polls = 0
    while True:
        attempts = fetcher(url, token, provider_range, timeout)
        polls += 1
        pending = _batch_pending(attempts, records, since, aliases)
        if not pending or waited + poll_seconds > wait_seconds or poll_seconds <= 0:
            break
        sleeper(poll_seconds)
        waited += poll_seconds

    rows = match_provider_attempts(attempts, records, aliases)
    if PROVIDER_SOURCES[source]["writes_workbook"]:
        rows = transfer_tokens_to_workbook(directory, rows, make_backup=make_backup)
    for row in rows:
        row.pop("_antwort_sha256", None)
    log_path = _write_provider_log(directory, source, rows)
    counts: Dict[str, int] = {}
    for row in rows:
        status = row.get("excel_status") or "–"
        counts[status] = counts.get(status, 0) + 1
    pending = _batch_pending(attempts, records, since, aliases)
    return {
        "quelle": source,
        "herkunft": credential_source,
        "modell_aliases": [name + "=" + provider for name, provider in sorted(aliases.items())],
        "range": provider_range,
        "abfragen": polls,
        "wartezeit_s": waited,
        "versuche": len(attempts),
        "ohne_tokenwert": sum(1 for row in attempts if row.get("status") == 200 and row.get("usage_tok") is None),
        "versuche_200_ohne_tokenwert_oder_zeit": sum(
            1 for row in attempts if row.get("status") == 200 and (row.get("usage_tok") is None or row.get("_ts") is None)),
        "mit_tokenwert": len(rows),
        "zugeordnet": sum(1 for row in rows if row["matched_blatt"]),
        "modell_ok": sum(1 for row in rows if row["model_abgleich"] == "ok"),
        "modell_alias": sum(1 for row in rows if row["model_abgleich"] == "alias"),
        "modell_unbekannt": sum(1 for row in rows if row["model_abgleich"] == "unbekannt"),
        "nicht_zugeordnet": sum(1 for row in rows if row["model_abgleich"] == "nicht_zugeordnet"),
        "zeitstempel_unlesbar": sum(1 for row in rows if row["model_abgleich"] == "zeitstempel_unlesbar"),
        "excel_status": counts,
        "offen": pending,
        "backup": session_backup_path(directory / "workbook.xlsx"),
        "log": str(log_path),
    }


# --------------------------------------------------------------------------
# Ergebnisse
# --------------------------------------------------------------------------

def _int_or_none(value) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def load_results(directory: Path) -> pd.DataFrame:
    """Long-Format je Blatt × Stufe. Fehlende Werte bleiben None (nie 0).

    Spiegelformeln (E7/F7 = Übergabe aus Übersicht M/N) werden ohne Excel-Cache
    gegen die Übersicht aufgelöst; nicht auflösbare Formeln bleiben None.
    """
    directory = Path(directory)
    manifest = load_manifest(directory)
    workbook = openpyxl.load_workbook(directory / "workbook.xlsx", data_only=True)
    workbook_formulas = openpyxl.load_workbook(directory / "workbook.xlsx", data_only=False)
    status = read_stack_status(workbook)
    overview_values = workbook["Übersicht"]
    # Beobachtete Promptrevision: Mappe (Übersicht!A1) vor Manifest; fehlt beides,
    # bleibt der Wert None (nie geraten).
    prompt_revision = read_prompt_revision(workbook) or manifest.observed.prompt_revision
    last_outcome: Dict[Tuple[str, str], str] = {}
    log_path = directory / TUTOR_LOG
    if log_path.exists():
        with log_path.open(encoding="utf-8-sig", newline="") as handle:
            for record in csv.DictReader(handle, delimiter=";"):
                last_outcome[(record.get("blatt", ""), record.get("hilfestufe", ""))] = record.get("outcome", "")
    rows = []
    for name in manifest.selection.sheets:
        ws = workbook[name]
        alias_tutor = ws.cell(row=2, column=5).value or None
        alias_judge = ws.cell(row=2, column=6).value or None
        for level in manifest.selection.levels:
            row = _find_level_row(ws, level)
            if row is None:
                continue
            hint = ws.cell(row=row, column=3).value
            token_value = ws.cell(row=row, column=4).value
            measured = parse_measured_tokens(token_value)
            human_bewertung = _resolve_mirror_cell(
                workbook_formulas[name].cell(row=row, column=5).value,
                overview_values,
            )
            human_grund = _resolve_mirror_cell(
                workbook_formulas[name].cell(row=row, column=6).value,
                overview_values,
            )
            rows.append({
                "blatt": name,
                "stufe": level,
                "prompt_revision": prompt_revision,
                "stack_status": status.get(name, {}).get("status") or None,
                "tutor_modell": alias_tutor,
                "judge_modell": alias_judge,
                "hinweis_vorhanden": bool(hint and str(hint).strip()),
                "tokens_geschätzt": None if measured else _int_or_none(token_value),
                "tokens_gemessen": measured[0] if measured else None,
                "kosten_eur": measured[1] if measured else None,
                "human_bewertung": _int_or_none(human_bewertung),
                "human_grund": human_grund,
                "judge_bewertung": _int_or_none(ws.cell(row=row, column=7).value),
                "judge_begründung": ws.cell(row=row, column=8).value or None,
                "letzter_lauf_tutor": last_outcome.get((name, str(level))) or None,
            })
    return pd.DataFrame(rows, columns=[
        "blatt", "stufe", "prompt_revision", "stack_status", "tutor_modell", "judge_modell", "hinweis_vorhanden",
        "tokens_geschätzt", "tokens_gemessen", "kosten_eur", "human_bewertung", "human_grund", "judge_bewertung",
        "judge_begründung", "letzter_lauf_tutor",
    ])


def summarize_results(df: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """Aggregationen getrennt nach Stufe, STACK-Status und Human↔Judge-Paaren."""
    if df.empty:
        empty = pd.DataFrame()
        return {"je_stufe": empty, "je_stufe_status": empty, "paare": empty, "heatmap": empty}
    by_level = df.groupby("stufe").agg(
        zeilen=("blatt", "count"),
        mit_hinweis=("hinweis_vorhanden", "sum"),
        judge_n=("judge_bewertung", "count"),
        judge_mittel=("judge_bewertung", "mean"),
        human_n=("human_bewertung", "count"),
        human_mittel=("human_bewertung", "mean"),
    ).reset_index()
    by_status = df.assign(stack_status=df["stack_status"].fillna("unbekannt")).groupby(
        ["stufe", "stack_status"]).agg(
        judge_n=("judge_bewertung", "count"),
        judge_mittel=("judge_bewertung", "mean"),
    ).reset_index()
    paired = df.dropna(subset=["human_bewertung", "judge_bewertung"])
    if paired.empty:
        pairs = pd.DataFrame([{"n": 0}])
    else:
        diff = paired["judge_bewertung"] - paired["human_bewertung"]
        spearman = None
        if len(paired) >= 3 and paired["human_bewertung"].nunique() > 1 and paired["judge_bewertung"].nunique() > 1:
            spearman = float(paired["human_bewertung"].corr(paired["judge_bewertung"], method="spearman"))
        pairs = pd.DataFrame([{
            "n": len(paired),
            "human_mittel": float(paired["human_bewertung"].mean()),
            "judge_mittel": float(paired["judge_bewertung"].mean()),
            "mittlere_abweichung_judge_minus_human": float(diff.mean()),
            "mittlere_absolute_abweichung": float(diff.abs().mean()),
            "exakte_übereinstimmung_anteil": float((diff == 0).mean()),
            "spearman": spearman,
        }])
    heatmap = df.pivot_table(index="blatt", columns="stufe", values="judge_bewertung", aggfunc="first")
    return {"je_stufe": by_level, "je_stufe_status": by_status, "paare": pairs, "heatmap": heatmap}


def export_results(directory: Path, df: pd.DataFrame, summaries: Dict[str, pd.DataFrame]) -> dict:
    """Schreibt derived/results_long.csv und derived/*.csv (UTF-8 mit BOM, ';')."""
    derived = Path(directory) / "derived"
    derived.mkdir(parents=True, exist_ok=True)
    written = {}
    targets = {
        "results_long.csv": (df, False),
        "summary_je_stufe.csv": (summaries["je_stufe"], False),
        "summary_je_stufe_status.csv": (summaries["je_stufe_status"], False),
        "summary_paare.csv": (summaries["paare"], False),
        "summary_heatmap.csv": (summaries["heatmap"], True),
    }
    for name, (frame, with_index) in targets.items():
        path = derived / name
        frame.to_csv(path, sep=";", index=with_index, encoding="utf-8-sig")
        written[name] = str(path)
    return written


# --------------------------------------------------------------------------
# Markdown-Berichte (offline; Tabellen aus den bereits gelesenen Werten)
# --------------------------------------------------------------------------

MARKDOWN_REPORT_NAME = "auswertung.md"
OVERALL_REPORT_NAME = "Gesamtauswertung.md"
UNKNOWN_REVISION_LABEL = "unbekannt"
_MARKDOWN_LIMITS = (
    "Grenzen: Human- und Judge-Werte bleiben getrennt und werden nie zu einer "
    "Gesamtnote verrechnet. Judge-Werte sind Modellbewertungen (Kalibrierungs"
    "artefakt), keine menschliche Evidenz und keine symbolische Verifikation. "
    "Fehlende Werte stehen als „–“ und bedeuten nicht „gut“ oder „geprüft“. "
    "Die Promptrevision ist eine konfigurierte Bedingung, kein Qualitätsnachweis; "
    "Unterschiede zwischen Revisionen sind ohne gleiche Aufgaben, Modelle und "
    "Stufen nicht vergleichbar."
)


def _md_cell(value) -> str:
    """Zellwert als Markdown-Text; fehlende Werte als „–“, nie geraten."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "–"
    if isinstance(value, float):
        text = "%.6g" % value
    else:
        text = str(value)
    if not text.strip():
        return "–"
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", "<br>")


def markdown_table(frame: pd.DataFrame, *, index: bool = False) -> str:
    """Rendert einen DataFrame als Markdown-Tabelle (ohne Fremdabhängigkeit)."""
    if frame is None or len(frame.columns) == 0:
        return "_keine Daten_"
    data = frame.reset_index() if index else frame
    if data.empty:
        return "_keine Zeilen_"
    headers = [_md_cell(column) for column in data.columns]
    lines = ["| " + " | ".join(headers) + " |",
             "| " + " | ".join("---" for _ in headers) + " |"]
    for row in data.itertuples(index=False, name=None):
        lines.append("| " + " | ".join(_md_cell(value) for value in row) + " |")
    return "\n".join(lines)


def _experiment_metadata(directory: Path, manifest: ExperimentManifest,
                         df: pd.DataFrame) -> Dict[str, object]:
    """Identität und Kennzahlen eines Experiments (nur beobachtete Werte)."""
    revision = None
    if not df.empty and "prompt_revision" in df.columns:
        values = sorted({str(value) for value in df["prompt_revision"].dropna() if str(value).strip()})
        revision = values[0] if len(values) == 1 else (", ".join(values) or None)
    revision = revision or manifest.observed.prompt_revision
    judge_models = sorted({str(value) for value in df["judge_modell"].dropna()
                           if str(value).strip()}) if not df.empty else []
    tutor_models = sorted({str(value) for value in df["tutor_modell"].dropna()
                           if str(value).strip()}) if not df.empty else []
    return {
        "experiment_id": manifest.experiment_id,
        "verzeichnis": str(directory),
        "beschreibung": manifest.description,
        "erstellt_utc": manifest.created_utc,
        "prompt_revision": revision,
        "tutor_modell": ", ".join(tutor_models) or None,
        "judge_modelle": ", ".join(judge_models) or None,
        "config_sha256": manifest.observed.config_sha256,
        "manual_judge_rule_id": manifest.observed.manual_judge_rule_id,
        "blaetter": len(manifest.selection.sheets),
        "stufen": ", ".join(str(level) for level in manifest.selection.levels),
        "zeilen": int(len(df)),
        "mit_hinweis": int(df["hinweis_vorhanden"].sum()) if not df.empty else 0,
        "human_n": int(df["human_bewertung"].count()) if not df.empty else 0,
        "human_mittel": float(df["human_bewertung"].mean()) if not df.empty
        and df["human_bewertung"].count() else None,
        "judge_n": int(df["judge_bewertung"].count()) if not df.empty else 0,
        "judge_mittel": float(df["judge_bewertung"].mean()) if not df.empty
        and df["judge_bewertung"].count() else None,
        "tokens_gemessen": int(df["tokens_gemessen"].sum()) if not df.empty
        and df["tokens_gemessen"].count() else None,
        "kosten_eur": float(df["kosten_eur"].sum()) if not df.empty
        and df["kosten_eur"].count() else None,
    }


def write_markdown_report(
    directory: Path,
    df: pd.DataFrame,
    summaries: Dict[str, pd.DataFrame],
    *,
    tables: Optional[Dict[str, pd.DataFrame]] = None,
    plots: Optional[Sequence[Path]] = None,
    title: Optional[str] = None,
) -> Path:
    """Schreibt die vollständige Auswertung als Markdown nach `derived/auswertung.md`.

    Enthält ausschließlich Ergebnisse (Kapitel, Tabellen, Abbildungsverweise),
    keinen Code. `tables` ergänzt in der übergebenen Reihenfolge weitere
    Kapitel (z. B. Kennzahlen, Verteilung, Status, Kosten).
    """
    directory = Path(directory)
    manifest = load_manifest(directory)
    meta = _experiment_metadata(directory, manifest, df)
    derived = directory / "derived"
    derived.mkdir(parents=True, exist_ok=True)
    target = derived / MARKDOWN_REPORT_NAME

    meta_frame = pd.DataFrame(
        [{"Feld": key, "Wert": value} for key, value in meta.items()]
    )
    parts: List[str] = [
        "# " + (title or ("Auswertung: " + manifest.experiment_id)),
        "",
        "Erzeugt (UTC): " + _utc_now(),
        "",
        "## 1. Experiment und Promptrevision",
        "",
        "Promptrevision (`TUTOR_PROMT_REVISION`): **"
        + str(meta["prompt_revision"] or UNKNOWN_REVISION_LABEL) + "**",
        "",
        markdown_table(meta_frame),
        "",
        "## 2. Ergebnisse je Stufe",
        "",
        markdown_table(summaries.get("je_stufe", pd.DataFrame()).round(3)),
        "",
        "## 3. Ergebnisse je Stufe und STACK-Status",
        "",
        markdown_table(summaries.get("je_stufe_status", pd.DataFrame()).round(3)),
        "",
        "## 4. Human ↔ Judge (nur beidseitig gefüllte Zeilen)",
        "",
        markdown_table(summaries.get("paare", pd.DataFrame()).round(3)),
        "",
        "## 5. Judge-Bewertungen je Blatt und Stufe",
        "",
        markdown_table(summaries.get("heatmap", pd.DataFrame()), index=True),
    ]
    chapter = 6
    for name, frame in (tables or {}).items():
        parts.extend(["", "## " + str(chapter) + ". " + str(name), "",
                      markdown_table(frame if isinstance(frame, pd.DataFrame) else pd.DataFrame(frame))])
        chapter += 1
    if plots:
        parts.extend(["", "## " + str(chapter) + ". Abbildungen", ""])
        for plot in plots:
            name = Path(plot).name
            parts.append("![" + name + "](" + name + ")")
        chapter += 1
    parts.extend(["", "## " + str(chapter) + ". Einzelwerte", "",
                  markdown_table(df), "",
                  "## " + str(chapter + 1) + ". Grenzen", "", _MARKDOWN_LIMITS, ""])
    target.write_text("\n".join(parts), encoding="utf-8")
    return target


def collect_experiment_overviews(root: Optional[Path] = None) -> Tuple[List[Dict[str, object]], List[str]]:
    """Liest alle Experimente eines Wurzelordners offline (Fehler werden gemeldet)."""
    root = Path(root) if root is not None else experiments_root()
    overviews: List[Dict[str, object]] = []
    problems: List[str] = []
    if not root.exists():
        return overviews, ["Kein Experimentordner: " + str(root)]
    for directory in sorted(path for path in root.iterdir() if path.is_dir()):
        if not (directory / "experiment.json").is_file():
            continue
        try:
            manifest = load_manifest(directory)
            df = load_results(directory)
        except (ExperimentError, KeyError, OSError, ValueError) as error:
            problems.append(directory.name + ": " + str(error)[:200])
            continue
        overviews.append(_experiment_metadata(directory, manifest, df))
    return overviews, problems


def write_overall_report(root: Optional[Path] = None, *, output: Optional[Path] = None) -> Path:
    """Schreibt `Gesamtauswertung.md` in den Wurzelordner der Experimente.

    Je Promptrevision (`TUTOR_PROMT_REVISION`) entsteht ein eigenes Kapitel mit
    mehreren Tabellen; Experimente ohne beobachtete Revision stehen im Kapitel
    „unbekannt“. Der Bericht fasst nur bereits gespeicherte Werte zusammen und
    startet weder Anfragen noch Bewertungen.
    """
    root = Path(root) if root is not None else experiments_root()
    overviews, problems = collect_experiment_overviews(root)
    target = Path(output) if output is not None else root / OVERALL_REPORT_NAME
    columns = ["experiment_id", "tutor_modell", "judge_modelle", "blaetter", "stufen",
               "zeilen", "mit_hinweis", "human_n", "human_mittel", "judge_n",
               "judge_mittel", "tokens_gemessen", "kosten_eur", "erstellt_utc"]

    groups: Dict[str, List[Dict[str, object]]] = {}
    for entry in overviews:
        groups.setdefault(str(entry["prompt_revision"] or UNKNOWN_REVISION_LABEL), []).append(entry)

    summary_rows = []
    for revision in sorted(groups):
        entries = groups[revision]
        human = [entry["human_mittel"] for entry in entries if entry["human_mittel"] is not None]
        judge = [entry["judge_mittel"] for entry in entries if entry["judge_mittel"] is not None]
        summary_rows.append({
            "prompt_revision": revision,
            "experimente": len(entries),
            "zeilen": sum(int(entry["zeilen"]) for entry in entries),
            "mit_hinweis": sum(int(entry["mit_hinweis"]) for entry in entries),
            "human_n": sum(int(entry["human_n"]) for entry in entries),
            "human_mittel_der_experimente": sum(human) / len(human) if human else None,
            "judge_n": sum(int(entry["judge_n"]) for entry in entries),
            "judge_mittel_der_experimente": sum(judge) / len(judge) if judge else None,
        })

    parts: List[str] = [
        "# Gesamtauswertung der manuellen Experimente",
        "",
        "Erzeugt (UTC): " + _utc_now(),
        "",
        "Quelle: " + str(root),
        "",
        "## 1. Überblick je Promptrevision",
        "",
        markdown_table(pd.DataFrame(summary_rows, columns=[
            "prompt_revision", "experimente", "zeilen", "mit_hinweis", "human_n",
            "human_mittel_der_experimente", "judge_n", "judge_mittel_der_experimente",
        ])),
        "",
        "Die Mittelwerte der Spalte „…_der_experimente“ mitteln Experimentmittel, "
        "nicht Einzelbewertungen; ungleiche Zeilenzahlen sind damit nicht gewichtet.",
    ]
    chapter = 2
    for revision in sorted(groups):
        entries = groups[revision]
        parts.extend([
            "",
            "## " + str(chapter) + ". Promptrevision `" + revision + "`",
            "",
            "Experimente: " + str(len(entries)),
            "",
            "### " + str(chapter) + ".1 Experimente",
            "",
            markdown_table(pd.DataFrame(entries, columns=columns)),
            "",
            "### " + str(chapter) + ".2 Identität",
            "",
            markdown_table(pd.DataFrame(entries, columns=[
                "experiment_id", "config_sha256", "manual_judge_rule_id",
                "beschreibung", "verzeichnis",
            ])),
        ])
        chapter += 1
    if problems:
        parts.extend(["", "## " + str(chapter) + ". Nicht lesbare Experimente", ""])
        parts.extend("- " + problem for problem in problems)
        chapter += 1
    parts.extend(["", "## " + str(chapter) + ". Grenzen", "", _MARKDOWN_LIMITS, ""])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(parts), encoding="utf-8")
    return target
