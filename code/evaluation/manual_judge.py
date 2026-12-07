"""Manuelle Skala: zweitmodellbasierte Bewertung des Bewertungsarbeitsbuchs.

Der Client liest die Rxx-Blaetter des manuellen Arbeitsbuchs, plant strikte
Requests und sendet sie an die geschuetzte Route
`POST /api/evaluation/manual-judge` (Bewertung 0-5 + Begruendung, Konvention
der manuellen Runde nach docs/eval/auswertung_erstantworten_AZ.md). Kein
direkter Providerzugriff, kein app.main-Import, keine Datenbank. Offline
(Default) entsteht nur Plan + Spaltenkoepfe; Live braucht --execute-live und
den Clienttoken `TUTOR_EVALUATION_TOKEN`.

Die manuelle-Skala-Bewertung ist ein Kalibrierungsartefakt der manuellen
Runde: getrennt von Humanratings und rubric-1.0-Judge-Ratings; sie fließt nie
in Forschungskennzahlen ein.
"""

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from evaluation.corpus import CorpusError
from evaluation.models import PROFILE_FLAG_NAMES
from evaluation.real_cases import load_hypotheses, load_validated_task

MANUAL_JUDGE_RULE_ID = "manual-judge-1.0"
LLM_BEWERTUNG_HEADER = "LLM Bewertung"
LLM_BEGRUENDUNG_HEADER = "LLM Begründung"
_SHEET_PATTERN_TOLERANT = r"R\d{2}"
_STATUS_MAP = {"Richtig": "correct", "Falsch": "incorrect"}


class ManualJudgeError(Exception):
    """Fehler der manuellen Skala-Bewertung."""


TransportOutcome = Tuple[Optional[int], Optional[dict], Optional[str], str]


def _default_transport(method: str, url: str, payload: Optional[dict], timeout: float) -> TransportOutcome:
    """Echter HTTP-Transport; Token nur aus der Umgebung, nie in URLs."""
    import requests

    token = os.getenv("TUTOR_EVALUATION_TOKEN", "")
    headers = {"X-Evaluation-Token": token} if token else {}
    if url.endswith("/api/evaluation/config") and not token:
        raise ManualJudgeError("TUTOR_EVALUATION_TOKEN ist für geschützte Anfragen erforderlich")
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
                "llm_bewertung_filled": sheet.cell(row=row, column=6).value not in (None, ""),
                "llm_begruendung_filled": sheet.cell(row=row, column=7).value not in (None, ""),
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
    """Ergänzt die Spaltenkoepfe LLM Bewertung / LLM Begründung (F6/G6)."""
    import re
    from openpyxl.styles import Alignment, Font

    wrap = Alignment(wrap_text=True, vertical="top")
    bold = Font(bold=True)
    changed = []
    for name in workbook.sheetnames:
        if not re.fullmatch(_SHEET_PATTERN_TOLERANT, name):
            continue
        sheet = workbook[name]
        bewertung_header = sheet.cell(row=6, column=6).value
        begruendung_header = sheet.cell(row=6, column=7).value
        if bewertung_header not in (None, "", LLM_BEWERTUNG_HEADER) or begruendung_header not in (
            None, "", LLM_BEGRUENDUNG_HEADER,
        ):
            raise ManualJudgeError(
                "Spalte F/G von " + name + " enthält unerwartete Inhalte: "
                + repr((bewertung_header, begruendung_header))
            )
        if bewertung_header == LLM_BEWERTUNG_HEADER and begruendung_header == LLM_BEGRUENDUNG_HEADER:
            continue
        cell = sheet.cell(row=6, column=6, value=LLM_BEWERTUNG_HEADER)
        cell.font = bold
        cell.alignment = wrap
        cell = sheet.cell(row=6, column=7, value=LLM_BEGRUENDUNG_HEADER)
        cell.font = bold
        cell.alignment = wrap
        sheet.column_dimensions["F"].width = 12
        sheet.column_dimensions["G"].width = 60
        changed.append(name)
    return changed


def build_manual_judge_payload(
    target: dict,
    hint_policy_level: dict,
    reference: dict,
    expected_correctness: Optional[str],
    expected_error: Optional[str],
) -> dict:
    """Strikter Request-Body für /api/evaluation/manual-judge."""
    hint = target["hint"]
    identifier = target["sheet"] + "-L" + str(target["level"])
    return {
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
        "generator_rule_settings": None,
        "policy_mode": "tutor",
    }


def _append_log(log_path: Path, record: dict) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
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
) -> dict:
    """Offline: Spalten + Plan. Live: Bewertung schreiben, niemals still wiederholen."""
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

    def _backup_once() -> Optional[Path]:
        if not make_backup:
            return None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        target = workbook_path.with_name(workbook_path.stem + ".backup-" + stamp + ".xlsx")
        if target.exists():
            return None
        import shutil

        shutil.copy2(workbook_path, target)
        return target

    def _save() -> None:
        _backup_once()
        workbook.save(workbook_path)

    if not execute_live:
        pending = [
            target for target in targets
            if not (target["llm_bewertung_filled"] or target["llm_begruendung_filled"])
        ]
        if columns_added:
            _save()
        return {
            "ok": True,
            "mode": "offline",
            "workbook": str(workbook_path),
            "columns_added": columns_added,
            "targets_total": len(targets),
            "targets_pending": len(pending),
            "by_level": {
                str(level): sum(1 for target in targets if target["level"] == level)
                for level in sorted({target["level"] for target in targets})
            },
            "question_id": reference["question_id"],
            "log_path": str(log_path),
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
        )
        attempted += 1
        url = base_url.rstrip("/") + "/api/evaluation/manual-judge"
        status, body, error, detail = dispatch("POST", url, payload, timeout)
        if status == 200 and isinstance(body, dict) and "manual_judgement" in body:
            judgement = body["manual_judgement"]
            sheet = workbook[target["sheet"]]
            sheet.cell(row=target["row"], column=6, value=int(judgement["bewertung"])).alignment = wrap
            sheet.cell(row=target["row"], column=7, value=str(judgement["begruendung"])).alignment = wrap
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
        "note": (
            "Manuelle-Skala-Bewertung: Kalibrierungsartefakt, getrennt von Human- "
            "und rubric-1.0-Ratings; keine Forschungskennzahl."
        ),
    }
