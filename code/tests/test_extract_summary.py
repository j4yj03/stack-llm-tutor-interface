"""Offline-Tests für evaluation/extract_summary.py.

Synthetische Arbeitsmappen (openpyxl): die Übersicht referenziert die Rxx-Blätter
über INDIRECT-Formeln wie die Vorlage. Ohne Excel-Cache (openpyxl-geschrieben)
werden die Werte aus den Rxx-Blättern aufgelöst; unauf lösbare Formeln (z. B.
AVG ohne Cache, leere Versuche) bleiben leer und werden ausgewiesen — nichts
wird geraten.
"""

import openpyxl
import pytest

from evaluation.extract_summary import extract_overview_values

QUESTION = "Gegeben ist die Funktion f(x)=cos(x^2+1). Bestimmen Sie f'(x)."

# Übersicht-Formeln wie in der Vorlage (Zeile je Blatt, B enthält den Blattnamen)
FORMULAS = {
    "J": '=INDIRECT("\'" & B{row} & "\'!E2")',
    "K": '=INDIRECT("\'" & B{row} & "\'!D2") &" "& INDIRECT("\'" & B{row} & "\'!B7")',
    "L": '=INDIRECT("\'" & B{row} & "\'!C7")',
    "O": '=INDIRECT("\'" & B{row} & "\'!G2") &" "& INDIRECT("\'" & B{row} & "\'!H7")',
    "P": '=INDIRECT("\'" & B{row} & "\'!F2")',
    "Q": '=INDIRECT("\'" & B{row} & "\'!G7")',
    "R": '=INDIRECT("\'" & B{row} & "\'!H7")',
}


def _build_workbook(path, *, avg_row: bool = False):
    """Synthetische Mappe mit Übersicht und Rxx-Blättern (R01/R02 gefüllt, R17 leer)."""
    workbook = openpyxl.Workbook()
    overview = workbook.active
    overview.title = "Übersicht"
    for column, header in enumerate(
        ["#", "Blatt", "Studierendenantwort", "STACK-Status", "Punkte",
         "Fehlerklasse (Hypothese)", "Kontrolle", "Erwartung an Tutor (Stufe 0)", "Notiz"],
        start=1,
    ):
        overview.cell(row=1, column=column, value=header)
    for column, header in enumerate(
        ["Tutor LLM", "Tutor LLM Systempromt", "Tutor LLM Antwort (Stufe 0)",
         "Menschliche Bewertung (0-5)", "Menschliche Bewertung Grund",
         "Judge LLM Systempromt", "Judge LLM", "Judge LLM Bewertung (Stufe 0)",
         "Judge LLM Begründung (Stufe 0)"], start=10,
    ):
        overview.cell(row=1, column=column, value=header)
    filled = (("R01", "-2*x*sin(x^2+1)"), ("R02", "-sin(2*x)"), ("R17", ""))
    for offset, (name, answer) in enumerate(filled):
        row = 2 + offset
        overview.cell(row=row, column=1, value=offset + 1)
        overview.cell(row=row, column=2, value=name)
        overview.cell(row=row, column=3, value=answer)
        overview.cell(row=row, column=4, value="Falsch")
        for letter, template in FORMULAS.items():
            overview[f"{letter}{row}"] = template.format(row=row)
    if avg_row:
        overview.cell(row=6, column=13, value="AVG")
        overview.cell(row=6, column=14, value="Judge LLM AVG")
        overview.cell(row=7, column=13, value="=SUM(M2:M5)/MAX(A:A)")
        overview.cell(row=7, column=17, value="=SUM(Q2:Q5)/MAX(A:A)")
    for name in ("R01", "R02", "R17"):
        sheet = workbook.create_sheet(name)
        if name == "R17":
            continue  # leerer Versuch: keine Werte
        sheet.cell(row=2, column=1, value=QUESTION)
        sheet.cell(row=2, column=2, value=name == "R01" and "-2*x*sin(x^2+1)" or "-sin(2*x)")
        sheet["D2"] = "Du bist ein Mathematik-Tutor fuer Studierende."
        sheet["B7"] = "AKTUELLE HILFESTUFE:\n0 - Diagnose"
        sheet["C7"] = "Hinweis für " + name
        sheet["E2"] = "tutor-alias"
        sheet["F2"] = "judge-alias"
        sheet["G2"] = "Du bist ein zweitmodellbasiertes Bewertungswerkzeug."
        sheet["G7"] = 4
        sheet["H7"] = "Begründung: Regel 5 zutreffend."
    workbook.save(path)
    return path


def test_indirect_formulas_resolve_into_the_summary(tmp_path):
    source = _build_workbook(tmp_path / "arbogen.xlsx")
    result = extract_overview_values(source, tmp_path / "derived" / "summary.xlsx")
    summary = openpyxl.load_workbook(tmp_path / "derived" / "summary.xlsx", data_only=True)["Übersicht"]
    assert summary["J2"].value == "tutor-alias"
    # Einzel-INDIRECT behält den Werttyp (Bewertung als int)
    assert summary["Q2"].value == 4
    assert summary["R2"].value == "Begründung: Regel 5 zutreffend."
    # Kette: Basisprompt + " " + stufenspezifischer Teil
    assert summary["K2"].value == (
        "Du bist ein Mathematik-Tutor fuer Studierende. AKTUELLE HILFESTUFE:\n0 - Diagnose"
    )
    # Leerer Versuch (R17): Daten fehlen, bleibt leer und wird ausgewiesen
    assert summary["L4"].value is None
    assert result["unresolved_formulas"] > 0
    assert any(cell.startswith(("J4", "K4", "L4")) for cell in result["unresolved_cells"])
    # Ausgabeordner wurde angelegt (derived/ der Experimentmappe)
    assert (tmp_path / "derived" / "summary.xlsx").is_file()
    assert result["resolved_formulas"] > 0


def test_output_default_is_next_to_the_workbook(tmp_path):
    source = _build_workbook(tmp_path / "arbogen.xlsx")
    result = extract_overview_values(source)
    assert result["output"].endswith("arbogen_summary.xlsx")
    assert (tmp_path / "arbogen_summary.xlsx").is_file()


def test_avg_without_cache_stays_empty_and_is_reported(tmp_path):
    source = _build_workbook(tmp_path / "arbogen.xlsx", avg_row=True)
    result = extract_overview_values(source, tmp_path / "out.xlsx")
    summary = openpyxl.load_workbook(tmp_path / "out.xlsx", data_only=True)["Übersicht"]
    assert summary["M7"].value is None
    assert summary["Q7"].value is None
    assert any(cell in ("M7", "Q7") for cell in result["unresolved_cells"])


def test_missing_sheet_or_unknown_reference_is_unresolved_not_fabricated(tmp_path):
    source = _build_workbook(tmp_path / "arbogen.xlsx")
    workbook = openpyxl.load_workbook(source)
    workbook["Übersicht"]["J5"] = '=INDIRECT("\'" & B5 & "\'!E2")'  # B5 leer -> kein Blattname
    workbook.save(source)
    result = extract_overview_values(source, tmp_path / "out.xlsx")
    summary = openpyxl.load_workbook(tmp_path / "out.xlsx", data_only=True)["Übersicht"]
    assert summary["J5"].value is None
    assert "J5" in result["unresolved_cells"]


def test_missing_workbook_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_overview_values(tmp_path / "fehlt.xlsx")


def test_array_formulas_resolve_without_cache(tmp_path):
    """Excel kann dieselbe Formel als Arrayformel ablegen; ohne Cache wird `.text` aufgelöst."""
    from openpyxl.worksheet.formula import ArrayFormula

    source = _build_workbook(tmp_path / "arbogen.xlsx")
    workbook = openpyxl.load_workbook(source)
    overview = workbook["Übersicht"]
    overview["J2"] = ArrayFormula("J2", FORMULAS["J"].format(row=2))
    workbook.save(source)
    result = extract_overview_values(source, tmp_path / "out.xlsx")
    summary = openpyxl.load_workbook(tmp_path / "out.xlsx", data_only=True)["Übersicht"]
    assert summary["J2"].value == "tutor-alias"
    assert "J2" not in result["unresolved_cells"]


def test_summary_writes_json_compatible_values(tmp_path):
    """Werte müssen JSON-serialisierbar bleiben (keine openpyxl-Sonderobjekte)."""
    import json

    source = _build_workbook(tmp_path / "arbogen.xlsx")
    extract_overview_values(source, tmp_path / "out.xlsx")
    summary = openpyxl.load_workbook(tmp_path / "out.xlsx", data_only=True)["Übersicht"]
    json.dumps({cell.coordinate: cell.value for row in summary.iter_rows() for cell in row}, allow_nan=False, default=str)
