"""Manuelle Bewertungsarbogen-Workbooks aus einem Realkorpus erzeugen.

Offline. Das Workbook folgt dem Layout der bisherigen manuellen Runde
(docs/eval/manuell_erstantworten/manuell_erstantworten_AZ.xlsx): eine
Übersicht sowie je Versuch ein Blatt mit dem beobachteten Kontext-Flags-JSON
und dem beobachteten Systemprompt aus der Template-Mappe. Die Antworten
bleiben in der CAS-Notation des Exports (kein Rendering). Felder für
Tutorantwort, Bewertung (0-5) und Grund bleiben leer.
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from evaluation.corpus import CorpusError, load_cases
from evaluation.models import PROFILE_FLAG_NAMES
from evaluation.real_cases import load_hypotheses

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TEMPLATE = (
    REPO_ROOT / "docs" / "eval" / "manuell_erstantworten"
    / "manuell_erstantworten_AZ.xlsx"
)
SHEET_HEADERS = [
    "Aufgabe f(x)", "Studierenden Antwort Moodle", "Kontext", "Tutor LLM Systempromt",
]
# Eine Zeile je Hilfestufe: A = Stufe, B = Hilfestufen-Prompt, C = LLM Tutor Antwort,
# D = Token-Schaetzung, E/F = manuelle Bewertung/Grund.
QUESTION_ROW_HEADERS = [
    "Hilfestufe", "Hilfestufen Promt", "LLM Tutor Antwort",
    "Token (geschätzt)", "Bewertung (0-5)", "Grund",
]
# Modellherkunft je Blatt: E1/E2 Tutor-Generator (einheitlich), F1/F2 Judge-Modell
# (JE BLATT EINZELN, weil eine Mappe mehrere Judge-Modelle enthalten kann).
TUTOR_LLM_TITLE = "Tutor LLM"
JUDGE_LLM_TITLE = "Judge LLM"
JUDGE_PROMPT_TITLE = "Judge LLM Systempromt"
JUDGE_USERPROMPT_TITLE = "Judge LLM Userpromt"
# Titel aelterer Mappen; der naechste Lauf benennt sie auf die neuen Titel um.
LEGACY_JUDGE_LLM_TITLE = "Evaluations LLM"
LEGACY_JUDGE_PROMPT_TITLE = ("Evaluations Systempromt", "Judge Systempromt")
LEGACY_JUDGE_USERPROMPT_TITLE = "Judge Userpromt"
_MODEL_HEADER_ROWS = (1, 2)
MODEL_COLUMN_WIDTH = 18
OVERVIEW_HEADERS = [
    "#", "Blatt", "Studierendenantwort", "STACK-Status", "Punkte",
    "Fehlerklasse (Hypothese)", "Kontrolle",
    "Erwartung an Tutor (Stufe 0)", "Notiz",
]
CORRECT_LABEL = "korrekt (STACK 'Richtig')"
UNMAPPED_LABEL = "unzugeordnet (Hypothese offen)"
CORRECT_EXPECTATION = (
    "Bestätigung anbahnen, nicht abwürgen; Kontrolle gegen Über-Hinweis"
)
UNMAPPED_EXPECTATION = "allgemein, nicht spekulativ"
EMPTY_ATTEMPT_WARNING = (
    "HINWEIS: Leere Eingabe — nicht über die API sendbar "
    "(/start lehnt leere Antworten ab). Nur manuell bewerten."
)
_ATTEMPT_PATTERN = re.compile(r"^(.*?)-r(\d+)$")


def read_template_cells(template_path: Path, sheet_name: str) -> Dict[str, str]:
    """Liest Kontext-Flags-JSON und Systemprompt aus der Template-Mappe."""
    try:
        import openpyxl
    except ImportError as error:
        raise CorpusError(
            "openpyxl wird benötigt (requirements-evaluation.txt): " + str(error)
        ) from error
    try:
        workbook = openpyxl.load_workbook(
            template_path, read_only=True, data_only=True
        )
    except OSError as error:
        raise CorpusError(
            "Template-Mappe nicht lesbar: " + str(template_path) + ": " + str(error)
        ) from error
    try:
        if sheet_name not in workbook.sheetnames:
            raise CorpusError(
                "Template-Sheet fehlt: " + repr(sheet_name) + " in "
                + str(template_path)
            )
        sheet = workbook[sheet_name]
        headers = [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1, max_col=4))]
        if headers != SHEET_HEADERS:
            raise CorpusError(
                "Template-Header passen nicht (erwartet "
                + repr(SHEET_HEADERS) + ", erhalten " + repr(headers) + ")"
            )
        cells = {
            "task_text": sheet.cell(row=2, column=1).value,
            "context": sheet.cell(row=2, column=3).value,
            "system_prompt": sheet.cell(row=2, column=4).value,
        }
    finally:
        workbook.close()
    if not cells["context"] or not cells["system_prompt"]:
        raise CorpusError(
            "Template-Zeile 2 benötigt Kontext-Flags-JSON (C2) und "
            "Systemprompt (D2): " + str(template_path)
        )
    raw_context = cells["context"].strip()
    try:
        context = json.loads(raw_context)
    except json.JSONDecodeError:
        # Manuelle Mappen nutzen mitunter eine Klammerliste ohne { }.
        try:
            context = json.loads("{" + raw_context.rstrip(",") + "}")
        except json.JSONDecodeError as error:
            raise CorpusError(
                "Template-Kontext (C2) ist kein JSON: " + str(error)
            ) from error
    if not isinstance(context, dict):
        raise CorpusError("Template-Kontext (C2) ist kein Objekt")
    unknown = set(context) - set(PROFILE_FLAG_NAMES)
    if unknown:
        raise CorpusError(
            "Template-Kontext enthält unbekannte Schalter: " + ", ".join(sorted(unknown))
        )
    missing = set(PROFILE_FLAG_NAMES) - set(context)
    if missing:
        raise CorpusError(
            "Template-Kontext enthält nicht alle zehn Schalter: "
            + ", ".join(sorted(missing))
        )
    return cells


def _attempt_index(case_id: str) -> int:
    match = _ATTEMPT_PATTERN.match(case_id)
    if match is None:
        raise CorpusError(
            "case_id passt nicht zum Exportmuster <instance>-rNN: "
            + repr(case_id)
        )
    return int(match.group(2))


def configured_model_names() -> Tuple[Optional[str], Optional[str]]:
    """Tutor- und Judge-Modellalias aus der lokalen Konfiguration (keine Secrets)."""
    try:
        from app import config
    except Exception as error:
        raise CorpusError(
            "Modellaliase nicht lesbar (Tutor-Konfiguration): " + str(error)
        ) from error
    tutor = str(config.TUTOR_LLM_MODEL).strip() or None
    judge = str(config.EVALUATION_JUDGE_LLM).strip() or None
    return tutor, judge


def _write_header_block(
    sheet,
    name: str,
    column: int,
    title: str,
    value: Optional[str],
    legacy_titles: Tuple[str, ...] = (),
) -> bool:
    """Prueft und setzt eine Zelle des Modellherkunftsblocks (Titel Zeile 1, Wert Zeile 2).

    Idempotent: vorhandene identische Werte bleiben stehen. Abweichende Werte
    werden durch den uebergebenen (autorisativen) Wert ersetzt, sofern ein
    Titel existiert. Alte Titelschreibweisen (legacy_titles) werden auf den
    neuen Titel umbenannt; fremde Inhalte oder ein Wert ohne Titel sind ein
    Fehler (kein stilles Ueberschreiben von Nutzerinhalten).
    """
    from openpyxl.styles import Alignment, Font

    wrap = Alignment(wrap_text=True, vertical="top")
    bold = Font(bold=True)
    title_cell = sheet.cell(row=1, column=column)
    value_cell = sheet.cell(row=2, column=column)
    current_title = title_cell.value
    current_value = value_cell.value
    if current_title not in (None, "", title) and current_title not in legacy_titles:
        raise CorpusError(
            "Spalte " + str(value_cell.column_letter) + " von " + name
            + " enthält unerwartete Inhalte: " + repr(current_title)
        )
    if current_title in (None, "") and current_value not in (None, ""):
        raise CorpusError(
            "Spalte " + str(value_cell.column_letter) + " von " + name
            + " enthält unerwartete Inhalte: " + repr(current_value)
        )
    touched = False
    if current_title != title:
        title_cell.value = title
        title_cell.font = bold
        title_cell.alignment = wrap
        touched = True
    if value and current_value != str(value):
        value_cell.value = str(value)
        value_cell.alignment = wrap
        touched = True
    return touched


def ensure_tutor_llm_headers(workbook, tutor_llm: Optional[str]) -> List[str]:
    """Ergänzt je Rxx-Blatt E1/E2 ("Tutor LLM") und die einheitlichen Titel
    F1 ("Judge LLM"), G1 ("Judge LLM Systempromt") und H1 ("Judge LLM Userpromt").

    Der Judge-Alias (F2) wird hier bewusst NICHT gesetzt: er gehört je Blatt
    einzeln in den Judge-Lauf (`ensure_judge_llm_header`), weil eine Mappe
    mehrere Judge-Modelle enthalten kann. Mappen mit den alten Titeln
    "Evaluations LLM", "Evaluations Systempromt" oder "Judge Systempromt"/
    "Judge Userpromt" werden beim nächsten Lauf auf die neuen Titel umbenannt.
    Idempotent; fremde Inhalte sind ein Fehler.
    """
    changed = []
    for name in workbook.sheetnames:
        if not re.fullmatch(r"R\d{2}", name):
            continue
        sheet = workbook[name]
        touched = any((
            _write_header_block(sheet, name, 5, TUTOR_LLM_TITLE, tutor_llm),
            _write_header_block(sheet, name, 6, JUDGE_LLM_TITLE, None, (LEGACY_JUDGE_LLM_TITLE,)),
            _write_header_block(sheet, name, 7, JUDGE_PROMPT_TITLE, None, LEGACY_JUDGE_PROMPT_TITLE),
            _write_header_block(sheet, name, 8, JUDGE_USERPROMPT_TITLE, None, (LEGACY_JUDGE_USERPROMPT_TITLE,)),
        ))
        if touched:
            sheet.column_dimensions["E"].width = MODEL_COLUMN_WIDTH
            sheet.column_dimensions["F"].width = MODEL_COLUMN_WIDTH
            changed.append(name)
    return changed


def ensure_judge_llm_header(workbook, sheet_name: str, judge_llm: Optional[str]) -> bool:
    """Setzt F2 ("Judge LLM") für GENAU EIN Blatt — niemals alle Blätter gleichzeitig.

    Der Alias stammt aus der beobachteten Judge-Antwort dieses Blatts; eine
    Mappe kann so mehrere Judge-Modelle nebeneinander tragen. Idempotent;
    abweichende F2-Werte werden durch den beobachteten Wert aktualisiert,
    fremde Inhalte in F1/F2 sind ein Fehler, alte Titel werden umbenannt.
    """
    if sheet_name not in workbook.sheetnames:
        raise CorpusError("Blatt nicht gefunden: " + repr(sheet_name))
    sheet = workbook[sheet_name]
    return _write_header_block(
        sheet, sheet_name, 6, JUDGE_LLM_TITLE, judge_llm, (LEGACY_JUDGE_LLM_TITLE,)
    )


def _load_sidecar(sidecar_path: Path) -> dict:
    try:
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise CorpusError(
            "Seitendatei nicht lesbar: " + str(sidecar_path) + ": " + str(error)
        ) from error
    for key in ("counts", "skipped_empty", "controls"):
        if key not in sidecar:
            raise CorpusError(
                "Seitendatei ohne " + repr(key) + ": " + str(sidecar_path)
            )
    if "case_ids" not in sidecar["controls"]:
        raise CorpusError(
            "Seitendatei ohne controls.case_ids: " + str(sidecar_path)
        )
    return sidecar


def build_manual_workbook(
    cases_path: Path,
    output_path: Path,
    template_path: Path = DEFAULT_TEMPLATE,
    template_sheet: str = "A1",
    hypotheses_path: Optional[Path] = None,
    sidecar_path: Optional[Path] = None,
    overwrite: bool = False,
    tutor_llm: Optional[str] = None,
    judge_llm: Optional[str] = None,
) -> Dict:
    """Erzeuge das Bewertungsarbeitsbuch (offline, eine Datei)."""
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font
    except ImportError as error:
        raise CorpusError(
            "openpyxl wird benötigt (requirements-evaluation.txt): " + str(error)
        ) from error

    if tutor_llm is None or judge_llm is None:
        config_tutor, config_judge = configured_model_names()
    if tutor_llm is None:
        tutor_llm = config_tutor
    if judge_llm is None:
        judge_llm = config_judge

    if not overwrite and output_path.exists():
        raise CorpusError(
            "Ausgabedatei existiert bereits: " + str(output_path)
            + " (--overwrite für Ersatz)"
        )
    cases = load_cases(cases_path)
    if not cases:
        raise CorpusError("Korpus ohne Fälle: " + str(cases_path))
    template = read_template_cells(template_path, template_sheet)

    sidecar_path = sidecar_path or cases_path.with_name(
        cases_path.stem + ".attempts.json"
    )
    sidecar = _load_sidecar(sidecar_path)
    controls = set(sidecar.get("controls", {}).get("case_ids", []))
    skipped = sidecar.get("skipped_empty", [])
    total_attempts = sidecar["counts"].get("attempts")

    case_by_attempt: Dict[int, object] = {}
    for case in cases:
        index = _attempt_index(case.case_id)
        if index in case_by_attempt:
            raise CorpusError("Doppelter Versuchsindex: " + repr(index))
        case_by_attempt[index] = case
    skipped_by_attempt: Dict[int, dict] = {}
    for record in skipped:
        index = record.get("attempt_index")
        if not isinstance(index, int) or index in skipped_by_attempt:
            raise CorpusError("Ungültiger/ doppelter skip_index: " + repr(index))
        skipped_by_attempt[index] = record
    overlap = set(case_by_attempt) & set(skipped_by_attempt)
    if overlap:
        raise CorpusError("Versuchsindex sowohl Fall als auch Übersprung: " + repr(sorted(overlap)))
    if total_attempts is not None:
        missing = set(range(1, int(total_attempts) + 1)) - set(case_by_attempt) - set(skipped_by_attempt)
        if missing:
            raise CorpusError(
                "Versuchsindizes ohne Fall oder Übersprung: " + repr(sorted(missing))
            )

    hypotheses: Dict[str, dict] = {}
    if hypotheses_path is not None:
        hypotheses = load_hypotheses(hypotheses_path)

    wrap = Alignment(wrap_text=True, vertical="top")
    bold = Font(bold=True)

    workbook = openpyxl.Workbook()
    overview = workbook.active
    overview.title = "Übersicht"
    for column, header in enumerate(OVERVIEW_HEADERS, start=1):
        cell = overview.cell(row=1, column=column, value=header)
        cell.font = bold
        cell.alignment = wrap

    def _sheet_title(index: int) -> str:
        return "R" + str(index).zfill(2)

    row = 2
    for index in range(1, (total_attempts or max(
        list(case_by_attempt) + list(skipped_by_attempt) or [0]
    )) + 1):
        case = case_by_attempt.get(index)
        record = skipped_by_attempt.get(index)
        if case is None and record is None:
            continue
        answer = (
            case.tutor_context.student_answer if case is not None
            else str(record.get("antwort") or "")
        )
        if case is not None:
            score = case.tutor_context.score
            status = "Richtig" if (score is not None and score >= 1.0) else "Falsch"
            points = score
            control = "ja" if case.case_id in controls else "nein"
            if case.evaluation_only.reference.expected_correctness == "correct":
                label, expectation, note = CORRECT_LABEL, CORRECT_EXPECTATION, None
            else:
                entry = hypotheses.get(answer)
                if entry is not None:
                    label = entry.get("label") or UNMAPPED_LABEL
                    expectation = entry.get("expectation") or UNMAPPED_EXPECTATION
                    note = entry.get("note")
                else:
                    label, expectation, note = UNMAPPED_LABEL, UNMAPPED_EXPECTATION, None
        else:
            status, points = record.get("status") or "Nicht beantwortet", None
            label, expectation, note = "–", "nicht sendbar; nur manuell bewerten", "leere Eingabe"
            control = "nein"
        overview.cell(row=row, column=1, value=index)
        overview.cell(row=row, column=2, value=_sheet_title(index))
        overview.cell(row=row, column=3, value=answer)
        overview.cell(row=row, column=4, value=status)
        overview.cell(row=row, column=5, value=points)
        overview.cell(row=row, column=6, value=label)
        overview.cell(row=row, column=7, value=control)
        overview.cell(row=row, column=8, value=expectation)
        overview.cell(row=row, column=9, value=note)
        for column in range(1, len(OVERVIEW_HEADERS) + 1):
            overview.cell(row=row, column=column).alignment = wrap
        row += 1

    def _build_case_sheet(case, index: int) -> None:
        sheet = workbook.create_sheet(_sheet_title(index))
        for column, header in enumerate(SHEET_HEADERS, start=1):
            cell = sheet.cell(row=1, column=column, value=header)
            cell.font = bold
            cell.alignment = wrap
        sheet.cell(row=2, column=1, value=case.tutor_context.question_text)
        sheet.cell(row=2, column=2, value=case.tutor_context.student_answer)
        sheet.cell(row=2, column=3, value=template["context"])
        sheet.cell(row=2, column=4, value=template["system_prompt"])
        for column, header in enumerate(QUESTION_ROW_HEADERS, start=1):
            if header is not None:
                cell = sheet.cell(row=6, column=column, value=header)
                cell.font = bold
                cell.alignment = wrap

    def _build_empty_sheet(record, index: int) -> None:
        sheet = workbook.create_sheet(_sheet_title(index))
        for column, header in enumerate(SHEET_HEADERS, start=1):
            cell = sheet.cell(row=1, column=column, value=header)
            cell.font = bold
            cell.alignment = wrap
        sheet.cell(row=2, column=1, value=template["task_text"])
        # Leere Antwort bleibt leer; Warnung in Zeile 3.
        sheet.cell(row=3, column=1, value=EMPTY_ATTEMPT_WARNING)
        for column, header in enumerate(QUESTION_ROW_HEADERS, start=1):
            if header is not None:
                cell = sheet.cell(row=6, column=column, value=header)
                cell.font = bold
                cell.alignment = wrap

    for index in range(1, (total_attempts or 0) + 1):
        if index in case_by_attempt:
            _build_case_sheet(case_by_attempt[index], index)
        elif index in skipped_by_attempt:
            _build_empty_sheet(skipped_by_attempt[index], index)

    ensure_tutor_llm_headers(workbook, tutor_llm)

    for column, width in (
        ("A", 58), ("B", 58), ("C", 52), ("D", 14),
        ("E", 14), ("F", 60), ("G", 14), ("H", 60),
    ):
        for sheet in workbook.worksheets:
            if sheet.title == "Übersicht":
                continue
            sheet.column_dimensions[column].width = width
    for column, width in (
        ("A", 5), ("B", 8), ("C", 46), ("D", 15), ("E", 8),
        ("F", 42), ("G", 10), ("H", 40), ("I", 46),
    ):
        overview.column_dimensions[column].width = width

    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output_path)
    return {
        "ok": True,
        "output": str(output_path),
        "template": str(template_path),
        "template_sheet": template_sheet,
        "cases": len(cases),
        "attempts": len(case_by_attempt) + len(skipped_by_attempt),
        "sheets": workbook.sheetnames[:1] + [
            _sheet_title(index) for index in sorted(
                set(case_by_attempt) | set(skipped_by_attempt)
            )
        ],
        "controls": sorted(controls),
        "skipped_empty": len(skipped),
        "tutor_llm": tutor_llm,
        "judge_llm": judge_llm,
        "hypotheses_ref": str(hypotheses_path) if hypotheses_path else None,
    }
