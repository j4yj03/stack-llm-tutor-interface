#!/usr/bin/env python3
"""Extract values from the Übersicht sheet (no formulas) into a summary workbook.

Wie die Vorlage/Realarunde zeigt, referenzieren die Spalten J-R der Übersicht
die Rxx-Blätter über INDIRECT-Formeln (`=INDIRECT("'"&B2&"'!E2")` usw.).
Wurde die Mappe von openpyxl geschrieben (Tutor-/Judge-Runde), existieren
keine gecachten Formelergebnisse; `data_only=True` lieferte dann nur None und
die Summary blieb leer. Diese Version löst solche INDIRECT-Ketten deshalb
selbst gegen die Rxx-Blätter auf (Werte, keine Neuberechnung); Formeln, die
sich nicht auflösen lassen (z. B. AVERAGE ohne Cache), bleiben leer und werden
im Ergebnis ausgeiesen - nichts wird geraten oder erfunden. Excel kann die
gleiche Formel auch als Arrayformel (Ctrl+Shift+Enter) ablegen; dann liefert
openpyxl ein `ArrayFormula`-Objekt statt eines Strings — auch diese werden
über ihren `.text` aufgelöst, sonst verlöre eine Mappe ohne Cache ihre
Übersicht-Spalten J-R.

Usage:
    python extract_summary.py <workbook.xlsx> [-o output.xlsx]

Example:
    python extract_summary.py ../docs/eval/manuell_erstantworten/real_klausur_erstantworten.xlsx
"""

import argparse
import re
import sys
from copy import copy
from pathlib import Path

import openpyxl
from openpyxl import Workbook
from openpyxl.utils import get_column_letter, column_index_from_string

# Kanonische INDIRECT-Form der Vorlage: "'" & <Zellbezug> & "'!<Spalte><Zeile>"
_INDIRECT_ARG = re.compile(
    r"\"'\"\s*&\s*([A-Z]{1,3}\d+)\s*&\s*\"'!([A-Z]{1,3}\d+)\""
)
_QUOTED = re.compile(r"\"([^\"]*)\"")
_CELL_REF = re.compile(r"^([A-Z]{1,3})(\d+)$")
_MAX_REPORTED_UNRESOLVED = 20


def _resolve_indirect_arg(arg: str, row: int, overview, values_wb):
    """Löst das Argument `"' " & B<row> & "'!E2"` zu dem Zellwert auf; sonst None."""
    match = _INDIRECT_ARG.fullmatch(arg.strip())
    if not match:
        return None
    ref, target = match.group(1), match.group(2)
    ref_match = _CELL_REF.match(ref)
    if ref_match is None or int(ref_match.group(2)) != row:
        return None  # Bezug aus einer anderen Zeile: nicht Teil der Vorlage
    sheet_name = overview.cell(
        row=row, column=column_index_from_string(ref_match.group(1))
    ).value
    if not isinstance(sheet_name, str) or not sheet_name.strip() or sheet_name not in values_wb.sheetnames:
        return None
    try:
        value = values_wb[sheet_name][target].value
    except (KeyError, AttributeError):
        return None
    if isinstance(value, str) and value.startswith("="):
        return None  # Formel ohne Cache: nicht berechenbar
    return value


def _resolve_formula(formula: str, row: int, overview, values_wb):
    """Löst eine Übersicht-Formel gegen die Mappe auf; None = nicht auflösbar.

    Nur die Vorlage-Form: Ketten aus INDIRECT("'" & <Bezug> & "'!<Zelle>") und
    Textliteralen, verknüpft mit "&". Eine Einzel-INDIRECT behält den Werttyp
    (z. B. Bewertung als int); Ketten werden wie in Excel als Text verkettet.
    """
    text = formula.lstrip("=").strip()
    pos = 0
    resolved = []
    expecting_operand = True
    while pos < len(text):
        char = text[pos]
        if char.isspace():
            pos += 1
            continue
        if expecting_operand:
            if text.startswith("INDIRECT(", pos):
                end = text.index(")", pos)
                value = _resolve_indirect_arg(text[pos + len("INDIRECT("):end], row, overview, values_wb)
                if value is None:
                    return None
                resolved.append(value)
                pos = end + 1
            else:
                quoted = _QUOTED.match(text, pos)
                if quoted is None:
                    return None  # z. B. AVERAGE(...): unbekanntes Muster
                resolved.append(quoted.group(1))
                pos = quoted.end()
            expecting_operand = False
        else:
            if char != "&":
                return None
            expecting_operand = True
            pos += 1
    if expecting_operand or not resolved:
        return None
    if len(resolved) == 1:
        return resolved[0]
    text_joined = "".join("" if item is None else str(item) for item in resolved)
    return text_joined if text_joined else None


def extract_overview_values(workbook_path, output_path=None):
    """Extract Übersicht values (cached or INDIRECT-resolved) into a new workbook.

    Args:
        workbook_path: Path to the source Excel workbook
        output_path: Optional path for output file. If None, uses <original>_summary.xlsx

    Returns:
        dict: Extraction information (paths, dims, resolved/unresolved counts)
    """
    workbook_path = Path(workbook_path)
    if not workbook_path.exists():
        raise FileNotFoundError(f"Workbook not found: {workbook_path}")

    if output_path is None:
        output_path = workbook_path.with_name(workbook_path.stem + "_summary.xlsx")
    else:
        output_path = Path(output_path)

    # data_only liefert gecachte Formelwerte (falls vorhanden) und Literale;
    # die zweite Mappe hält die Formeln selbst.
    wb_values = openpyxl.load_workbook(workbook_path, data_only=True)
    wb_formulas = openpyxl.load_workbook(workbook_path, data_only=False)

    if "Übersicht" not in wb_values.sheetnames:
        raise ValueError("Workbook does not contain an 'Übersicht' sheet")

    ws_values = wb_values["Übersicht"]
    ws_formulas = wb_formulas["Übersicht"]

    wb_new = Workbook()
    ws_new = wb_new.active
    ws_new.title = "Übersicht"

    resolved_count = 0
    unresolved_count = 0
    unresolved_cells = []

    for row in ws_formulas.iter_rows():
        for cell in row:
            value = ws_values.cell(row=cell.row, column=cell.column).value
            # ArrayFormeln (Excel: Ctrl+Shift+Enter) liefern ein Objekt statt eines
            # Strings; ihr Formeltext steht in .text. Ohne Cache wird er aufgelöst.
            formula_text = cell.value
            if hasattr(formula_text, "text"):
                formula_text = formula_text.text
            if value is None and isinstance(formula_text, str) and formula_text.startswith("="):
                resolved = _resolve_formula(formula_text, cell.row, ws_values, wb_values)
                if resolved is None:
                    unresolved_count += 1
                    if len(unresolved_cells) < _MAX_REPORTED_UNRESOLVED:
                        unresolved_cells.append(
                            f"{get_column_letter(cell.column)}{cell.row}"
                        )
                else:
                    resolved_count += 1
                value = resolved
            new_cell = ws_new.cell(row=cell.row, column=cell.column, value=value)
            if cell.has_style:
                new_cell.font = copy(cell.font)
                new_cell.alignment = copy(cell.alignment)
                new_cell.fill = copy(cell.fill)
                new_cell.border = copy(cell.border)

    for col_letter, dim in ws_formulas.column_dimensions.items():
        ws_new.column_dimensions[col_letter].width = dim.width

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb_new.save(output_path)

    # Zelle A1 trägt die Promptrevision (TUTOR_PROMT_REVISION) der Mappe; sie
    # wird unverändert mitkopiert. Die alte Kopfzeile "#" bedeutet "unbekannt".
    revision = ws_new.cell(row=1, column=1).value
    revision = str(revision).strip() if revision is not None else ""
    if revision in ("", "#"):
        revision = None

    return {
        "success": True,
        "prompt_revision": revision,
        "source": str(workbook_path),
        "output": str(output_path),
        "rows": ws_formulas.max_row,
        "columns": ws_formulas.max_column,
        "resolved_formulas": resolved_count,
        "unresolved_formulas": unresolved_count,
        "unresolved_cells": unresolved_cells,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Extract values from Übersicht sheet (no formulas) to a new summary file"
    )
    parser.add_argument(
        "workbook",
        help="Path to the source Excel workbook (e.g., real_klausur_erstantworten.xlsx)"
    )
    parser.add_argument(
        "-o", "--output",
        help="Output path (default: <workbook>_summary.xlsx)"
    )

    args = parser.parse_args()

    try:
        result = extract_overview_values(args.workbook, args.output)
        print("✓ Extracted Übersicht sheet successfully")
        print(f"  Source: {result['source']}")
        print(f"  Output: {result['output']}")
        print(f"  Rows: {result['rows']}, Columns: {result['columns']}")
        print(f"  Promptrevision (A1): {result['prompt_revision'] or 'unbekannt'}")
        print(f"  Aufgeloeste INDIRECT-Formeln: {result['resolved_formulas']}")
        print(f"  Nicht aufgeloest (leer gelassen): {result['unresolved_formulas']}"
              + (f" {result['unresolved_cells']}" if result["unresolved_cells"] else ""))
        return 0
    except Exception as e:
        print(f"✗ Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
