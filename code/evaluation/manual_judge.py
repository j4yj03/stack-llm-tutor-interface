"""Manuelle Skala: zweitmodellbasierte Bewertung des Bewertungsarbeitsbuchs.

Der Client liest die Rxx-Blaetter des manuellen Arbeitsbuchs, plant strikte
Requests und sendet sie an die geschuetzte Route
`POST /api/evaluation/manual-judge` (Bewertung 0-5 + Begruendung, Konvention
der manuellen Runde nach docs/eval/auswertung_erstantworten_AZ.md). Kein
direkter Providerzugriff, kein app.main-Import, keine Datenbank. Offline
(Default) entsteht nur Plan + Spaltenkoepfe; Live braucht --execute-live und
den Client-Credential `EVALUATION_LLM_API_KEY` (sonst `TUTOR_LLM_API_KEY`).
Je Blatt erscheint der USER-Teil
des Bewertungsprompts (erste bewertete Zeile) in H1/H2 ("Judge LLM
Userpromt"); gefuellte H2-Zellen bleiben stehen. Der Judge-Alias wird JE
BLATT einzeln in F2 ("Judge LLM") aus der beobachteten Antwort geschrieben —
nie alle Blaetter gleichzeitig, weil eine Mappe mehrere Judge-Modelle
enthalten koennen. Der komplette Prompt je Zeile wird bewusst NICHT mehr in
die Mappe geschrieben (die fruehere Spalte I "LLM Promt" ist entfernt); die
beobachteten Prompts liegen im Judge-Log bzw. der Serverantwort.

Die manuelle-Skala-Bewertung ist ein Kalibrierungsartefakt der manuellen
Runde: getrennt von Humanratings und rubric-1.0-Judge-Ratings; sie fließt nie
in Forschungskennzahlen ein.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from evaluation.corpus import CorpusError
from evaluation.credentials import evaluation_credential
from evaluation.manual_export import (
    JUDGE_PROMPT_TITLE,
    JUDGE_USERPROMPT_TITLE,
    LEGACY_JUDGE_PROMPT_TITLE,
    LEGACY_JUDGE_USERPROMPT_TITLE,
    ensure_judge_llm_header,
    ensure_tutor_llm_headers,
)
from evaluation.models import PROFILE_FLAG_NAMES
from evaluation.real_cases import load_hypotheses, load_validated_task

MANUAL_JUDGE_RULE_ID = "manual-judge-1.1"
JUDGE_BEWERTUNG_HEADER = "Judge LLM Bewertung"
JUDGE_BEGRUENDUNG_HEADER = "Judge LLM Begründung"
# Titel aelterer Mappen; der naechste Lauf benennt sie auf die neuen Titel um.
LEGACY_JUDGE_BEWERTUNG_HEADER = "LLM Bewertung"
LEGACY_JUDGE_BEGRUENDUNG_HEADER = "LLM Begründung"
LEGACY_LLM_PROMPT_HEADER = "LLM Promt"  # entfernte Spalte I aelterer Mappen
JUDGE_USERPROMPT_COLUMN = 8  # Spalte H2: USER-Teil des Bewertungsprompts je Blatt
_SHEET_PATTERN_TOLERANT = r"R\d{2}"
_STATUS_MAP = {"Richtig": "correct", "Falsch": "incorrect"}
MIN_JUDGE_MAX_TOKENS = 3000  # Befund I-15: die Realrunde brauchte 3000 Tokens (Standard 1200 -> 502)
JUDGE_LOG_COLUMNS = [
    "timestamp_utc", "sheet", "level", "review_id", "hint_sha256", "outcome", "bewertung",
    "begruendung", "judge_model", "config_sha256", "rule_id", "http_status", "detail", "server_detail",
    "sent_utc",
]
_RULE_SETTING_KEYS = ("diagnosis_mode", "ask_activating_question", "hide_hint_level", "enforce_word_limit")


class ManualJudgeError(Exception):
    """Fehler der manuellen Skala-Bewertung."""


TransportOutcome = Tuple[Optional[int], Optional[dict], Optional[str], str]


def _default_transport(method: str, url: str, payload: Optional[dict], timeout: float) -> TransportOutcome:
    """Echter HTTP-Transport; Token nur aus der Umgebung, nie in URLs."""
    import requests

    token = evaluation_credential()
    headers = {"X-Evaluation-Token": token} if token else {}
    if url.endswith("/api/evaluation/config") and not token:
        raise ManualJudgeError(
            "EVALUATION_LLM_API_KEY (oder TUTOR_LLM_API_KEY) ist für geschützte Anfragen erforderlich"
        )
    try:
        if method == "GET":
            response = requests.get(url, headers=headers, timeout=timeout, verify=True, allow_redirects=False)
        else:
            response = requests.post(
                url, json=payload, headers=headers, timeout=timeout, verify=True, allow_redirects=False
            )
        try:
            body = response.json()
        except ValueError:
            body = None
        return response.status_code, body, None, ""
    except requests.Timeout:
        return None, None, "timeout", "Transport-Timeout; Ergebnis unklar."
    except requests.ConnectionError:
        return None, None, "connection", "Verbindungsfehler; Ergebnis unklar."
    except requests.RequestException:
        return None, None, "request", "Transportfehler; Ergebnis unklar."


def _parse_context_flags(raw) -> Optional[dict]:
    if raw is None or not str(raw).strip():
        return None
    text = str(raw).strip()
    try:
        flags = json.loads(text)
    except json.JSONDecodeError:
        try:
            flags = json.loads("{" + text.rstrip(",") + "}")
        except json.JSONDecodeError as error:
            raise ManualJudgeError("Kontext-Flags (C2) sind kein JSON: " + str(error)) from error
    if not isinstance(flags, dict):
        raise ManualJudgeError("Kontext-Flags (C2) sind kein Objekt")
    unknown = set(flags) - set(PROFILE_FLAG_NAMES)
    if unknown:
        raise ManualJudgeError("Unbekannte Kontextschalter: " + ", ".join(sorted(unknown)))
    missing = set(PROFILE_FLAG_NAMES) - set(flags)
    if missing:
        raise ManualJudgeError("Kontext-Flags unvollständig: " + ", ".join(sorted(missing)))
    return flags


def read_manual_targets(workbook) -> List[dict]:
    """Alle bewertbaren Tutorantworten: Zeile je Blatt/Stufe mit gefüllter Spalte C."""
    import re

    targets = []
    for name in workbook.sheetnames:
        if not re.fullmatch(_SHEET_PATTERN_TOLERANT, name):
            continue
        sheet = workbook[name]
        question_text = sheet.cell(row=2, column=1).value
        answer = sheet.cell(row=2, column=2).value
        context = _parse_context_flags(sheet.cell(row=2, column=3).value)
        if not question_text or not str(answer or "").strip():
            continue
        for row in range(7, (sheet.max_row or 6) + 1):
            value = sheet.cell(row=row, column=1).value
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            hint = sheet.cell(row=row, column=3).value
            if hint is None or not str(hint).strip():
                continue
            targets.append({
                "sheet": name,
                "row": row,
                "level": int(value),
                "question_text": str(question_text),
                "student_answer": str(answer).strip(),
                "hint": str(hint).strip(),
                "context_options": context,
                "llm_bewertung_filled": sheet.cell(row=row, column=7).value not in (None, ""),
                "llm_begruendung_filled": sheet.cell(row=row, column=8).value not in (None, ""),
            })
    return targets


def read_stack_status(workbook) -> Dict[str, dict]:
    """Kappt den Übersicht-Status je Blatt (reales STACK-Ergebnis, authoritative)."""
    if "Übersicht" not in workbook.sheetnames:
        return {}
    overview = workbook["Übersicht"]
    status = {}
    for row in range(2, (overview.max_row or 1) + 1):
        sheet_name = overview.cell(row=row, column=2).value
        if not sheet_name:
            continue
        raw_status = overview.cell(row=row, column=4).value
        punkte = overview.cell(row=row, column=5).value
        status[str(sheet_name).strip()] = {
            "status": str(raw_status).strip() if raw_status else "",
            "punkte": float(punkte) if isinstance(punkte, (int, float)) and not isinstance(punkte, bool) else None,
        }
    return status


def sheet_tutor_llm(workbook, sheet_name: str) -> Optional[str]:
    """Gespeicherter Generatoralias (E2 "Tutor LLM") des Blatts oder None."""
    if sheet_name not in workbook.sheetnames:
        return None
    value = workbook[sheet_name].cell(row=2, column=5).value
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _require_distinct_judge_alias(
    workbook,
    judge_model: Optional[str],
    sheet_name: str,
) -> None:
    """Die manuelle Skala braucht einen distinkten Judge: gleicher Alias wie
    der gespeicherte Generatoralias (E2) des Blatts ist ein harter Fehler
    (beobachtete Same-Model-Fehlanwendung, siehe diagnose_judge_rubrik_und_
    provider_abgleich_2026-12-07.md). Alias-Verschiedenheit bleibt trotzdem
    kein Beweis unabhängiger Modellgewichte."""
    if not judge_model:
        return
    tutor_llm = sheet_tutor_llm(workbook, sheet_name)
    if tutor_llm and tutor_llm == judge_model:
        raise ManualJudgeError(
            "Judge-Alias muss vom Generatoralias verschieden sein: Blatt "
            + sheet_name + " (Tutor LLM=" + tutor_llm
            + ", Judge=" + judge_model + ")"
        )


def load_reference(task_path: Path) -> dict:
    task = load_validated_task(task_path)
    solution = task["model_solution"]
    return {
        "question_id": task["question_id"],
        "reference_answer": solution["final_answer"],
        "equivalent_forms": list(solution.get("equivalent_forms", [])),
    }


def load_expected_errors(hypotheses_path: Optional[Path]) -> Dict[str, Optional[str]]:
    if hypotheses_path is None:
        return {}
    hypotheses = load_hypotheses(hypotheses_path)
    return {
        answer: entry.get("expected_diagnosis")
        for answer, entry in hypotheses.items()
    }


def ensure_llm_columns(workbook) -> List[str]:
    """Ergänzt/benannt die Judge-Spaltenkoepfe G6 ("Judge LLM Bewertung") und
    H6 ("Judge LLM Begründung") um.

    Alte Titel ("LLM Bewertung"/"LLM Begründung") werden umbenannt. Die
    fruehere Spalte I ("LLM Promt", kompletter Prompt je Zeile) wird nicht
    mehr genutzt: existiert sie mit ihrem bekannten Titel, wird die Spalte
    entfernt (Inhalt ist vom Werkzeug geschriebene, beobachtete Prompts);
    fremde Inhalte sind ein Fehler (kein stilles Ueberschreiben).
    """
    import re
    from openpyxl.styles import Alignment, Font

    wrap = Alignment(wrap_text=True, vertical="top")
    bold = Font(bold=True)
    changed = []
    for name in workbook.sheetnames:
        if not re.fullmatch(_SHEET_PATTERN_TOLERANT, name):
            continue
        sheet = workbook[name]
        bewertung_header = sheet.cell(row=6, column=7).value
        begruendung_header = sheet.cell(row=6, column=8).value
        prompt_header = sheet.cell(row=6, column=9).value
        if bewertung_header not in (
            None, "", JUDGE_BEWERTUNG_HEADER, LEGACY_JUDGE_BEWERTUNG_HEADER,
        ) or begruendung_header not in (
            None, "", JUDGE_BEGRUENDUNG_HEADER, LEGACY_JUDGE_BEGRUENDUNG_HEADER,
        ):
            raise ManualJudgeError(
                "Spalte G/H von " + name + " enthält unerwartete Inhalte: "
                + repr((bewertung_header, begruendung_header))
            )
        column_removed = False
        if prompt_header in (None, "", LEGACY_LLM_PROMPT_HEADER):
            if prompt_header in (None, ""):
                # Ohne Titel darf in I kein Inhalt stehen (Fremdinhalt-Schutz).
                for row in range(7, (sheet.max_row or 6) + 1):
                    if sheet.cell(row=row, column=9).value not in (None, ""):
                        raise ManualJudgeError(
                            "Spalte I von " + name + " enthält Inhalte ohne Titel: "
                            + repr(sheet.cell(row=row, column=9).value)
                        )
            else:
                sheet.delete_cols(9)
                column_removed = True
        else:
            raise ManualJudgeError(
                "Spalte I von " + name + " enthält unerwartete Inhalte: "
                + repr(prompt_header)
            )
        changed_sheet = False
        if bewertung_header != JUDGE_BEWERTUNG_HEADER or begruendung_header != JUDGE_BEGRUENDUNG_HEADER:
            cell = sheet.cell(row=6, column=7, value=JUDGE_BEWERTUNG_HEADER)
            cell.font = bold
            cell.alignment = wrap
            cell = sheet.cell(row=6, column=8, value=JUDGE_BEGRUENDUNG_HEADER)
            cell.font = bold
            cell.alignment = wrap
            changed_sheet = True
        if changed_sheet or column_removed:
            sheet.column_dimensions["G"].width = 12
            sheet.column_dimensions["H"].width = 60
            changed.append(name)
    return changed


def _judge_system_prompt(response_body) -> Optional[str]:
    """Systemprompt des Bewertungslaufs aus der Antwort (prompt_messages) oder None."""
    for message in (response_body or {}).get("prompt_messages") or []:
        if isinstance(message, dict) and message.get("role") == "system":
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content
    return None


def _user_prompt_from_response(response_body) -> Optional[str]:
    """USER-Teil des Bewertungsprompts aus der Antwort (prompt_messages) oder None."""
    for message in (response_body or {}).get("prompt_messages") or []:
        if isinstance(message, dict) and message.get("role") == "user":
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content
    return None


def _ensure_judge_prompt_cells(sheet, name: str, prompt: str) -> bool:
    """Ergaenzt G1/G2 ("Judge LLM Systempromt") idempotent; Fremdinhalt ist ein Fehler.

    Alte Mappen mit den Titeln "Evaluations Systempromt" oder "Judge
    Systempromt" werden umbenannt.
    """
    from openpyxl.styles import Alignment, Font

    wrap = Alignment(wrap_text=True, vertical="top")
    bold = Font(bold=True)
    title_cell = sheet.cell(row=1, column=7)
    value_cell = sheet.cell(row=2, column=7)
    current_title = title_cell.value
    current_value = value_cell.value
    if current_title not in (None, "", JUDGE_PROMPT_TITLE) + LEGACY_JUDGE_PROMPT_TITLE:
        raise ManualJudgeError(
            "Spalte G von " + name + " enthält unerwartete Inhalte: " + repr(current_title)
        )
    if current_title in (None, "") and current_value not in (None, ""):
        raise ManualJudgeError(
            "Spalte G von " + name + " enthält unerwartete Inhalte: " + repr(current_value)
        )
    changed = False
    if current_title != JUDGE_PROMPT_TITLE:
        title_cell.value = JUDGE_PROMPT_TITLE
        title_cell.font = bold
        title_cell.alignment = wrap
        changed = True
    if prompt and current_value != prompt:
        value_cell.value = prompt
        value_cell.alignment = wrap
        changed = True
    return changed


def _ensure_judge_user_prompt_cells(sheet, name: str, user_prompt: str) -> bool:
    """Ergaenzt H1/H2 ("Judge LLM Userpromt"); gefuellte H2 bleibt stehen.

    H2 bekommt den USER-Teil des Bewertungsprompts der ersten bewerteten Zeile
    des Blatts; spaetere Zeilen ueberschreiben ihn nicht (der USER-Teil
    variiert je Zeile). Fremdinhalt in H1/H2 ohne Titel ist ein Fehler; alte
    Mappen mit dem Titel "Judge Userpromt" werden umbenannt.
    """
    from openpyxl.styles import Alignment, Font

    wrap = Alignment(wrap_text=True, vertical="top")
    bold = Font(bold=True)
    title_cell = sheet.cell(row=1, column=JUDGE_USERPROMPT_COLUMN)
    value_cell = sheet.cell(row=2, column=JUDGE_USERPROMPT_COLUMN)
    current_title = title_cell.value
    current_value = value_cell.value
    if current_title not in (None, "", JUDGE_USERPROMPT_TITLE, LEGACY_JUDGE_USERPROMPT_TITLE):
        raise ManualJudgeError(
            "Spalte H von " + name + " enthält unerwartete Inhalte: " + repr(current_title)
        )
    if current_title in (None, "") and current_value not in (None, ""):
        raise ManualJudgeError(
            "Spalte H von " + name + " enthält unerwartete Inhalte: " + repr(current_value)
        )
    changed = False
    if current_title != JUDGE_USERPROMPT_TITLE:
        title_cell.value = JUDGE_USERPROMPT_TITLE
        title_cell.font = bold
        title_cell.alignment = wrap
        changed = True
    if user_prompt and current_value in (None, ""):
        value_cell.value = user_prompt
        value_cell.alignment = wrap
        changed = True
    return changed


def _generator_rule_settings(config_body: dict) -> Optional[dict]:
    """Beobachtete Tutorregel-Schalter aus der geschützten Konfiguration (I-14)."""
    rules = (config_body.get("configuration") or {}).get("tutor_rules") or {}
    if not all(key in rules for key in _RULE_SETTING_KEYS):
        return None
    return {key: rules[key] for key in _RULE_SETTING_KEYS}


def build_manual_judge_payload(
    target: dict,
    hint_policy_level: dict,
    reference: dict,
    expected_correctness: Optional[str],
    expected_error: Optional[str],
    generator_rule_settings: Optional[dict] = None,
    judge_model: Optional[str] = None,
) -> dict:
    """Strikter Request-Body für /api/evaluation/manual-judge.

    Ohne die optionalen Argumente entsteht der bisherige Payload (Regression).
    `judge_model` wird nur gesetzt, wenn angefordert.
    """
    hint = target["hint"]
    identifier = target["sheet"] + "-L" + str(target["level"])
    payload = {
        "review_id": identifier,
        "target_attempt_id": identifier,
        "hint_sha256": hashlib.sha256(hint.encode("utf-8")).hexdigest(),
        "question_text": target["question_text"],
        "student_answer": target["student_answer"],
        "hint": hint,
        "hint_level": target["level"],
        "stage": "diagnostic" if target["level"] == 0 else "hint",
        "hint_policy": hint_policy_level,
        "reference_answer": reference["reference_answer"],
        "equivalent_forms": reference["equivalent_forms"],
        "expected_correctness": expected_correctness,
        "expected_error": expected_error,
        "observed_context_options": target["context_options"],
        "generator_rule_settings": generator_rule_settings,
        "policy_mode": "tutor",
    }
    if judge_model:
        payload["judge_model"] = judge_model
    return payload


def _append_log(log_path: Path, record: dict) -> None:
    """Judge-Log: CSV (Semikolon) bei Endung .csv, sonst JSON-Lines (Legacy).

    Bei CSV bleibt der Kopf einer bestehenden Datei maßgeblich: ältere Dateien ohne
    neue Spalten (z. B. `sent_utc`) werden in ihrer Spaltenreihenfolge weitergeschrieben.
    """
    import csv

    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.suffix.lower() == ".csv":
        if log_path.exists():
            with log_path.open(encoding="utf-8-sig", newline="") as handle:
                header = next(csv.reader(handle, delimiter=";"), None) or JUDGE_LOG_COLUMNS
            with log_path.open("a", encoding="utf-8", newline="") as handle:
                csv.writer(handle, delimiter=";").writerow([
                    "" if record.get(column) is None else record.get(column) for column in header
                ])
            return
        with log_path.open("a", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle, delimiter=";")
            writer.writerow(JUDGE_LOG_COLUMNS)
            writer.writerow([
                "" if record.get(column) is None else record.get(column) for column in JUDGE_LOG_COLUMNS
            ])
        return
    with log_path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def run_manual_judge(
    workbook_path: Path,
    task_path: Path,
    hypotheses_path: Optional[Path] = None,
    base_url: str = "http://127.0.0.1:8000",
    limit: Optional[int] = None,
    overwrite: bool = False,
    make_backup: bool = True,
    execute_live: bool = False,
    timeout: float = 420.0,
    transport: Optional[Callable[[str, str, Optional[dict], float], TransportOutcome]] = None,
    log_path: Optional[Path] = None,
    skip_review_ids: Optional[set] = None,
    judge_model: Optional[str] = None,
    backup_dir: Optional[Path] = None,
    expected_config_sha256: Optional[str] = None,
) -> dict:
    """Offline: reiner Plan, KEINE Mappenänderung (I-08). Live: Bewertung schreiben,
    niemals still wiederholen. Ein Backup je Aufruf/Sitzung (I-05)."""
    try:
        import openpyxl
        from openpyxl.styles import Alignment
    except ImportError as error:
        raise ManualJudgeError("openpyxl wird benötigt (requirements-evaluation.txt): " + str(error)) from error

    if not workbook_path.is_file():
        raise ManualJudgeError("Arbeitsmappe nicht gefunden: " + str(workbook_path))
    workbook = openpyxl.load_workbook(workbook_path)
    columns_added = ensure_llm_columns(workbook)
    targets = read_manual_targets(workbook)
    stack_status = read_stack_status(workbook)
    reference = load_reference(task_path)
    expected_errors = load_expected_errors(hypotheses_path)
    log_path = log_path or workbook_path.with_name(workbook_path.stem + ".manual_judge_log.jsonl")
    backup_state = {"done": False, "path": None}

    def _backup_once() -> Optional[Path]:
        if backup_state["done"]:
            return None
        backup_state["done"] = True
        if not make_backup:
            return None
        import shutil

        target_dir = backup_dir or workbook_path.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        target = target_dir / (workbook_path.stem + ".backup-" + stamp + ".xlsx")
        counter = 1
        while target.exists():
            target = target_dir / (workbook_path.stem + ".backup-" + stamp + "-" + str(counter) + ".xlsx")
            counter += 1
        shutil.copy2(workbook_path, target)
        backup_state["path"] = str(target)
        return target

    def _save() -> None:
        _backup_once()
        workbook.save(workbook_path)

    if not execute_live:
        pending = [
            target for target in targets
            if not (target["llm_bewertung_filled"] or target["llm_begruendung_filled"])
        ]
        return {
            "ok": True,
            "mode": "offline",
            "workbook": str(workbook_path),
            "columns_added": columns_added,
            "model_headers_added": [],
            "tutor_llm": None,
            "judge_llm": judge_model or None,
            "targets_total": len(targets),
            "targets_pending": len(pending),
            "by_level": {
                str(level): sum(1 for target in targets if target["level"] == level)
                for level in sorted({target["level"] for target in targets})
            },
            "question_id": reference["question_id"],
            "log_path": str(log_path),
            "backup": None,
            "note": "Offline: keine Netzwerkaufrufe, keine LLM-Bewertungen geschrieben.",
        }

    dispatch = transport or _default_transport
    config_url = base_url.rstrip("/") + "/api/evaluation/config"
    status, body, error, detail = dispatch("GET", config_url, None, timeout)
    if status != 200 or not isinstance(body, dict):
        raise ManualJudgeError(
            "Geschuetzte Konfiguration nicht lesbar (HTTP "
            + repr(status) + "): " + (detail or "")
        )
    policy_levels = (body.get("configuration") or {}).get("hint_policy") or {}
    if body.get("manual_judge_rule_id") != MANUAL_JUDGE_RULE_ID:
        raise ManualJudgeError(
            "Server unterstützt die manuelle Skala nicht (manual_judge_rule_id="
            + repr(body.get("manual_judge_rule_id")) + ")"
        )
    config_sha256 = body.get("config_sha256")
    judge_rule = body.get("manual_judge_rule_id")
    judge_model_configured = body.get("judge_model")
    judge_parameters = body.get("judge_parameters") or {}
    max_tokens = judge_parameters.get("max_tokens")
    if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens < MIN_JUDGE_MAX_TOKENS:
        raise ManualJudgeError(
            "EVALUATION_JUDGE_MAX_TOKENS=" + repr(max_tokens) + " liegt unter "
            + str(MIN_JUDGE_MAX_TOKENS) + " (Befund I-15: Truncation/502 möglich)"
        )
    if expected_config_sha256 and config_sha256 != expected_config_sha256:
        raise ManualJudgeError(
            "Konfigurationsdrift: erwartet " + expected_config_sha256 + ", Server meldet "
            + repr(config_sha256) + " — kein Schreibvorgang"
        )
    generator_rule_settings = _generator_rule_settings(body)

    generation = (body.get("configuration") or {}).get("generation") or {}
    tutor_llm = generation.get("model")  # nur Information; E2 je Zeile ist autoritativ
    judge_llm = judge_model or judge_model_configured
    if not judge_llm:
        raise ManualJudgeError(
            "Kein Judge-Modell: JUDGE_MODEL setzen oder EVALUATION_JUDGE_LLM am Server konfigurieren"
        )
    # Nur Titel (E1/F1/G1/H1); keine Modellwerte in E2 schreiben (I-06).
    model_headers_added = ensure_tutor_llm_headers(workbook, None)
    if columns_added or model_headers_added:
        _save()

    wrap = Alignment(wrap_text=True, vertical="top")
    attempted = written = skipped_filled = errors = rate_limited = 0
    ordered = sorted(targets, key=lambda t: (t["sheet"], t["level"]))
    skip = skip_review_ids or set()
    ordered = [target for target in ordered
               if target["sheet"] + "-L" + str(target["level"]) not in skip]
    filled = [
        target for target in ordered
        if target["llm_bewertung_filled"] or target["llm_begruendung_filled"]
    ]
    planned = ordered if overwrite else [
        target for target in ordered
        if not (target["llm_bewertung_filled"] or target["llm_begruendung_filled"])
    ]
    if not overwrite:
        skipped_filled = len(filled)
    if limit is not None:
        planned = planned[:limit]
    # Fail-fast vor dem ersten Request: ein Judge-Alias wie der gespeicherte
    # Generatoralias (E2) eines zu bewertenden Blatts invalidiert den Pass.
    for target in ordered:
        _require_distinct_judge_alias(workbook, judge_llm, target["sheet"])
    for target in planned:
        if not overwrite and (target["llm_bewertung_filled"] or target["llm_begruendung_filled"]):
            skipped_filled += 1
            continue
        hint_policy_level = policy_levels.get(str(target["level"]))
        if not hint_policy_level:
            raise ManualJudgeError(
                "Aktive Policy kennt Stufe " + str(target["level"]) + " nicht"
            )
        sheet_status = stack_status.get(target["sheet"], {})
        expected_correctness = _STATUS_MAP.get(sheet_status.get("status", ""))
        if expected_correctness is None and sheet_status.get("status"):
            expected_correctness = "unknown"
        payload = build_manual_judge_payload(
            target,
            hint_policy_level,
            reference,
            expected_correctness,
            expected_errors.get(target["student_answer"]),
            generator_rule_settings=generator_rule_settings,
            judge_model=judge_model or None,
        )
        attempted += 1
        url = base_url.rstrip("/") + "/api/evaluation/manual-judge"
        sent_utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        status, body, error, detail = dispatch("POST", url, payload, timeout)
        if status == 200 and isinstance(body, dict) and "manual_judgement" in body:
            # Beobachteter Alias ist authoritative; gleich dem gespeicherten
            # Generatoralias (E2) invalidiert die Bewertung (Same-Model-Pass).
            try:
                _require_distinct_judge_alias(
                    workbook, body.get("judge_model"), target["sheet"]
                )
            except ManualJudgeError:
                _append_log(log_path, {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    "sheet": target["sheet"],
                    "level": target["level"],
                    "review_id": payload["review_id"],
                    "hint_sha256": payload["hint_sha256"],
                    "judge_model": body.get("judge_model"),
                    "rule_id": body.get("manual_judge_rule_id"),
                    "outcome": "alias_conflict",
                    "http_status": status,
                })
                raise
            judgement = body["manual_judgement"]
            sheet = workbook[target["sheet"]]
            sheet.cell(row=target["row"], column=7, value=int(judgement["bewertung"])).alignment = wrap
            sheet.cell(row=target["row"], column=8, value=str(judgement["begruendung"])).alignment = wrap
            judge_prompt = _judge_system_prompt(body)
            if judge_prompt:
                _ensure_judge_prompt_cells(sheet, target["sheet"], judge_prompt)
            user_prompt = _user_prompt_from_response(body)
            if user_prompt:
                _ensure_judge_user_prompt_cells(sheet, target["sheet"], user_prompt)
            # Judge-Alias je Blatt einzeln aus der beobachteten Antwort.
            ensure_judge_llm_header(workbook, target["sheet"], body.get("judge_model"))
            _save()
            written += 1
            _append_log(log_path, {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "sheet": target["sheet"],
                "level": target["level"],
                "review_id": payload["review_id"],
                "hint_sha256": payload["hint_sha256"],
                "bewertung": judgement["bewertung"],
                "begruendung": judgement["begruendung"],
                "judge_model": body.get("judge_model"),
                "config_sha256": body.get("config_sha256"),
                "rule_id": body.get("manual_judge_rule_id"),
                "outcome": "written",
                "http_status": status,
                "sent_utc": sent_utc,
            })
            continue
        record = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "sheet": target["sheet"],
            "level": target["level"],
            "review_id": payload["review_id"],
            "hint_sha256": payload["hint_sha256"],
            "outcome": "rate_limited" if status == 429 else ("transport_" + error if error else "error"),
            "http_status": status,
            "detail": detail,
        }
        if status is not None and not detail:
            if isinstance(body, dict):
                server_detail = str(body.get("detail", ""))[:300]
            elif body is not None:
                server_detail = repr(body)[:300]
            else:
                server_detail = ""
            if server_detail:
                record["server_detail"] = server_detail
        _append_log(log_path, record)
        if status == 429 or (status is None and error):
            rate_limited += 1
            break
        errors += 1
        break

    return {
        "ok": errors == 0 and rate_limited == 0,
        "mode": "live",
        "workbook": str(workbook_path),
        "columns_added": columns_added,
        "model_headers_added": model_headers_added,
        "tutor_llm": tutor_llm,
        "judge_llm": judge_llm,
        "targets_total": len(targets),
        "attempted": attempted,
        "written": written,
        "skipped_filled": skipped_filled,
        "rate_limited": rate_limited,
        "errors": errors,
        "config_sha256": config_sha256,
        "judge_rule": judge_rule,
        "judge_model_configured": judge_model_configured,
        "log_path": str(log_path),
        "backup": backup_state["path"],
        "note": (
            "Manuelle-Skala-Bewertung: Kalibrierungsartefakt, getrennt von Human- "
            "und rubric-1.0-Ratings; keine Forschungskennzahl."
        ),
    }
