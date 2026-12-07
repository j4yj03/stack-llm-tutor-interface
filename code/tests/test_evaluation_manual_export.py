"""Offline-Tests für den Bewertungsarbogen-Generator (evaluation.manual_export)."""

import json
from pathlib import Path

import pytest

from evaluation.corpus import CorpusError
from evaluation.models import PROFILE_FLAG_NAMES
from evaluation.real_cases import real_cases_from_export
from tests.test_evaluation_real_cases import (
    COS_TASK,
    _correct,
    _export,
    _wrong,
)

from evaluation.manual_export import (
    build_manual_workbook,
    read_template_cells,
)

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None

pytestmark_on_openpyxl = pytest.mark.skipif(
    openpyxl is None, reason="openpyxl nicht installiert"
)


def _build_template(path: Path, context: str = None, system_prompt: str = "SYSTEM-PROMPT-FIXTURE") -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "A1"
    for column, header in enumerate(
        ["Aufgabe f(x)", "Studierenden Antwort Moodle", "Kontext", "LLM Systempromt"],
        start=1,
    ):
        sheet.cell(row=1, column=column, value=header)
    sheet.cell(row=2, column=1, value="Gegeben ist die Funktion f(x)=cos(x^2+1). Differenzieren Sie f einmal nach x.")
    sheet.cell(row=2, column=2, value="-2*x*sin(x^2+1)")
    flags = {
        name: name in (
            "include_question_text", "include_student_answer",
            "include_diagnosis_code",
        )
        for name in PROFILE_FLAG_NAMES
    }
    sheet.cell(row=2, column=3, value=context if context is not None else json.dumps(flags))
    sheet.cell(row=2, column=4, value=system_prompt)
    workbook.save(path)


def _corpus_fixture(tmp_path: Path, hypotheses=None):
    records = [
        _correct("-2*x*sin(x^2+1)"),
        _correct("-sin(x^2+1)*2*x"),
        _correct("-2*x*sin(x^2+1)"),
        _wrong("-sin(2*x)"),
        _wrong("cos(2*x)"),
        {
            "versuch_status": "finished",
            "funktion": "\\[ f(x) = {\\cos \\left( x^2+1 \\right)}.\\]",
            "antwort": "",
            "richtige_antwort": "-(2*x*sin(x^2+1))",
            "status": "Nicht beantwortet",
            "punkte": None,
            "max_punkte": 1,
        },
    ]
    export_path = _export(tmp_path, records)
    hypotheses_path = None
    if hypotheses is not None:
        payload = {"schema_version": "1.0", "status": "hypothesis", "entries": hypotheses}
        hypotheses_path = tmp_path / "hypothesen.json"
        hypotheses_path.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
    cases, report = real_cases_from_export(
        export_path=export_path,
        task_path=COS_TASK,
        function="f(x)=cos(x^2+1)",
        hypotheses_path=hypotheses_path,
    )
    cases_path = tmp_path / "real.jsonl"
    from evaluation.real_cases import write_real_cases

    write_real_cases(cases, cases_path)
    sidecar_path = tmp_path / "real.attempts.json"
    sidecar_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return cases_path, sidecar_path, hypotheses_path


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_workbook_structure_and_template_copy(tmp_path: Path):
    template_path = tmp_path / "template.xlsx"
    _build_template(template_path)
    cases_path, sidecar_path, hypotheses_path = _corpus_fixture(tmp_path, hypotheses=[
        {"answer": "-sin(2*x)", "expected_diagnosis": "outer_applied_to_inner_derivative",
         "label": "Innerer Fehler", "expectation": "Struktur prüfen", "note": None},
    ])
    output_path = tmp_path / "arbogen.xlsx"
    result = build_manual_workbook(
        cases_path=cases_path,
        output_path=output_path,
        template_path=template_path,
        hypotheses_path=hypotheses_path,
        sidecar_path=sidecar_path,
    )
    assert result["attempts"] == 6
    assert result["skipped_empty"] == 1

    workbook = openpyxl.load_workbook(output_path)
    assert workbook.sheetnames[0] == "Übersicht"
    expected_sheets = ["R01", "R02", "R03", "R04", "R05", "R06"]
    assert workbook.sheetnames[1:] == expected_sheets

    overview = workbook["Übersicht"]
    assert overview.cell(row=1, column=1).value == "#"
    assert overview.cell(row=1, column=3).value == "Studierendenantwort"
    assert overview.cell(row=1, column=7).value == "Kontrolle"
    # R01: korrekt, erste einzigartige Form -> Kontrolle ja; R03 Duplikat -> nein.
    rows = {
        overview.cell(row=row, column=2).value: {
            "answer": overview.cell(row=row, column=3).value,
            "status": overview.cell(row=row, column=4).value,
            "points": overview.cell(row=row, column=5).value,
            "label": overview.cell(row=row, column=6).value,
            "control": overview.cell(row=row, column=7).value,
            "expectation": overview.cell(row=row, column=8).value,
        }
        for row in range(2, overview.max_row + 1)
    }
    assert rows["R01"]["status"] == "Richtig"
    assert rows["R01"]["points"] == 1.0
    assert rows["R01"]["label"].startswith("korrekt (STACK")
    assert rows["R01"]["control"] == "ja"
    assert rows["R03"]["control"] == "nein"
    assert rows["R03"]["answer"] == rows["R01"]["answer"]
    assert rows["R04"]["label"] == "Innerer Fehler"
    assert rows["R04"]["expectation"] == "Struktur prüfen"
    assert rows["R05"]["label"] == "unzugeordnet (Hypothese offen)"
    assert rows["R05"]["status"] == "Falsch"
    assert rows["R06"]["points"] is None
    assert rows["R06"]["status"] == "Nicht beantwortet"
    assert rows["R06"]["expectation"].startswith("nicht sendbar")

    sheet = workbook["R04"]
    assert sheet.cell(row=1, column=1).value == "Aufgabe f(x)"
    assert sheet.cell(row=1, column=4).value == "LLM Systempromt"
    assert sheet.cell(row=2, column=1).value.startswith(
        "Gegeben ist die Funktion f(x)=cos(x^2+1)."
    )
    assert sheet.cell(row=2, column=2).value == "-sin(2*x)"
    template = read_template_cells(template_path, "A1")
    assert sheet.cell(row=2, column=3).value == template["context"]
    assert sheet.cell(row=2, column=4).value == template["system_prompt"]
    assert sheet.cell(row=6, column=1).value == "Hilfestufe"
    assert sheet.cell(row=6, column=3).value == "LLM Tutor Antwort"
    assert sheet.cell(row=6, column=4).value == "Bewertung (0-5)"
    assert sheet.cell(row=6, column=5).value == "Grund"
    assert sheet.cell(row=7, column=1).value is None

    empty_sheet = workbook["R06"]
    assert empty_sheet.cell(row=2, column=2).value is None
    assert "nicht über die API sendbar" in empty_sheet.cell(row=3, column=1).value


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_template_validation_and_overwrite(tmp_path: Path):
    template_path = tmp_path / "template.xlsx"
    _build_template(template_path)
    cases_path, sidecar_path, hypotheses_path = _corpus_fixture(tmp_path)

    cells = read_template_cells(template_path, "A1")
    assert cells["task_text"].startswith("Gegeben ist die Funktion")

    broken = tmp_path / "broken.xlsx"
    _build_template(broken, context='{"include_score": true}')
    with pytest.raises(CorpusError, match="Schalter"):
        read_template_cells(broken, "A1")

    _build_template(broken, context=json.dumps(
        {name: False for name in PROFILE_FLAG_NAMES}
    ), system_prompt=None)
    with pytest.raises(CorpusError, match="Systemprompt"):
        read_template_cells(broken, "A1")

    output_path = tmp_path / "arbogen.xlsx"
    build_manual_workbook(
        cases_path=cases_path,
        output_path=output_path,
        template_path=template_path,
        sidecar_path=sidecar_path,
    )
    with pytest.raises(CorpusError, match="existiert bereits"):
        build_manual_workbook(
            cases_path=cases_path,
            output_path=output_path,
            template_path=template_path,
            sidecar_path=sidecar_path,
        )
    build_manual_workbook(
        cases_path=cases_path,
        output_path=output_path,
        template_path=template_path,
        sidecar_path=sidecar_path,
        overwrite=True,
    )

    with pytest.raises(CorpusError, match="Seitendatei"):
        build_manual_workbook(
            cases_path=cases_path,
            output_path=tmp_path / "anderer.xlsx",
            template_path=template_path,
            sidecar_path=tmp_path / "fehlt.json",
        )


@pytest.mark.skipif(
    openpyxl is None
    or not Path("..", "docs", "eval", "kettenregel_klausur2_wise25_26",
                "klausur2pz_ce11_frage12_kettenregel.json").exists(),
    reason="openpyxl oder reale Klausurdaten nicht verfügbar",
)
def test_real_workbook_matches_az_layout():
    """End-to-End: reale Dateien -> Arbeitsbuch im AZ-Layout (offline)."""
    from tests.test_evaluation_real_cases import (
        REAL_EXPORT,
        REAL_HYPOTHESES,
        REAL_XML,
    )

    cases, report = real_cases_from_export(
        export_path=REAL_EXPORT,
        task_path=COS_TASK,
        function="f(x)=cos(x^2+1)",
        hypotheses_path=REAL_HYPOTHESES,
        question_export_path=REAL_XML,
    )
    cases_path = Path("evaluation", "imports", "real_klausur_cases.jsonl")
    sidecar_path = Path("evaluation", "imports", "real_klausur_cases.attempts.json")
    if not cases_path.exists() or not sidecar_path.exists():
        pytest.skip("Korpus/Sidecar noch nicht erzeugt (CLI-Schritt ausführen)")
    with sidecar_path.open(encoding="utf-8") as handle:
        committed = json.load(handle)
    assert committed["counts"] == report["counts"]
    output_path = Path(
        "..", "docs", "eval", "manuell_erstantworten",
        "real_klausur_erstantworten.xlsx",
    )
    if not output_path.exists():
        pytest.skip("Arbeitsbuch noch nicht erzeugt (CLI-Schritt ausführen)")
    workbook = openpyxl.load_workbook(output_path, read_only=True)
    try:
        assert workbook.sheetnames[0] == "Übersicht"
        # Alle 33 Versuchsblätter vorhanden; zusätzliche manuelle Blätter erlaubt.
        expected_sheets = {"R" + str(index).zfill(2) for index in range(1, 34)}
        assert expected_sheets <= set(workbook.sheetnames)
        overview = workbook["Übersicht"]
        assert overview.cell(row=1, column=7).value == "Kontrolle"
        # Die exakte Kontrollzahl ist Nutzerbesitz der manuellen Runde (kann
        # nachträglich angepasst sein); der Test prüft die Struktur.
        controls = sum(
            1 for row in range(2, overview.max_row + 1)
            if overview.cell(row=row, column=7).value == "ja"
        )
        assert controls >= 1
    finally:
        workbook.close()
