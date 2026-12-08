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
    JUDGE_LLM_TITLE,
    JUDGE_PROMPT_TITLE,
    JUDGE_USERPROMPT_TITLE,
    LEGACY_JUDGE_LLM_TITLE,
    LEGACY_JUDGE_USERPROMPT_TITLE,
    TUTOR_LLM_TITLE,
    build_manual_workbook,
    configured_model_names,
    ensure_judge_llm_header,
    ensure_tutor_llm_headers,
    read_template_cells,
)

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None

pytestmark_on_openpyxl = pytest.mark.skipif(
    openpyxl is None, reason="openpyxl nicht installiert"
)


def _model_header_workbook(path: Path) -> "openpyxl.Workbook":
    workbook = openpyxl.Workbook()
    workbook.active.title = "Übersicht"
    sheet = workbook.create_sheet("R01")
    for column, header in enumerate(
        ["Aufgabe f(x)", "Studierenden Antwort Moodle", "Kontext", "Tutor LLM Systempromt"], start=1,
    ):
        sheet.cell(row=1, column=column, value=header)
    return workbook


def _build_template(path: Path, context: str = None, system_prompt: str = "SYSTEM-PROMPT-FIXTURE") -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "A1"
    for column, header in enumerate(
        ["Aufgabe f(x)", "Studierenden Antwort Moodle", "Kontext", "Tutor LLM Systempromt"],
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
        tutor_llm="tutor-export-alias",
        judge_llm="judge-export-alias",
    )
    assert result["attempts"] == 6
    assert result["skipped_empty"] == 1
    assert result["tutor_llm"] == "tutor-export-alias"
    assert result["judge_llm"] == "judge-export-alias"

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
    assert sheet.cell(row=1, column=4).value == "Tutor LLM Systempromt"
    assert sheet.cell(row=2, column=1).value.startswith(
        "Gegeben ist die Funktion f(x)=cos(x^2+1)."
    )
    assert sheet.cell(row=2, column=2).value == "-sin(2*x)"
    template = read_template_cells(template_path, "A1")
    assert sheet.cell(row=2, column=3).value == template["context"]
    assert sheet.cell(row=2, column=4).value == template["system_prompt"]
    assert sheet.cell(row=6, column=1).value == "Hilfestufe"
    assert sheet.cell(row=6, column=2).value == "Hilfestufen Promt"
    assert sheet.cell(row=6, column=3).value == "LLM Tutor Antwort"
    assert sheet.cell(row=6, column=4).value == "Token (geschätzt)"
    assert sheet.cell(row=6, column=5).value == "Bewertung (0-5)"
    assert sheet.cell(row=6, column=6).value == "Grund"
    assert sheet.cell(row=7, column=1).value is None
    for sheet_name in ("R01", "R04", "R06"):
        sheet = workbook[sheet_name]
        assert sheet.cell(row=1, column=5).value == "Tutor LLM"
        assert sheet.cell(row=2, column=5).value == "tutor-export-alias"
        assert sheet.cell(row=1, column=6).value == "Judge LLM"
        # Der Judge-Alias wird bewusst NICHT global gesetzt (je Blatt im Judge-Lauf).
        assert sheet.cell(row=2, column=6).value is None
        assert sheet.cell(row=1, column=7).value == "Judge LLM Systempromt"
        assert sheet.cell(row=2, column=7).value is None
        assert sheet.cell(row=1, column=8).value == "Judge LLM Userpromt"
        assert sheet.cell(row=2, column=8).value is None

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


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_model_headers_idempotent_and_conflict():
    workbook = _model_header_workbook(Path("unused.xlsx"))
    changed = ensure_tutor_llm_headers(workbook, "tutor-a")
    assert changed == ["R01"]
    sheet = workbook["R01"]
    assert sheet.cell(row=1, column=5).value == TUTOR_LLM_TITLE
    assert sheet.cell(row=2, column=5).value == "tutor-a"
    assert sheet.cell(row=1, column=6).value == JUDGE_LLM_TITLE
    # Der Judge-Alias (F2) wird bewusst nicht hier gesetzt (je Blatt im Judge-Lauf).
    assert sheet.cell(row=2, column=6).value is None
    assert sheet.cell(row=1, column=7).value == JUDGE_PROMPT_TITLE
    assert sheet.cell(row=1, column=8).value == JUDGE_USERPROMPT_TITLE
    assert sheet.cell(row=2, column=7).value is None
    assert sheet.cell(row=2, column=8).value is None
    # Zweiter Lauf: identische Werte sind kein neuer Eintrag.
    assert ensure_tutor_llm_headers(workbook, "tutor-a") == []
    # Abweichender autoritativer Wert aktualisiert die Zelle.
    changed = ensure_tutor_llm_headers(workbook, "tutor-b")
    assert changed == ["R01"]
    assert sheet.cell(row=2, column=5).value == "tutor-b"
    # Übersicht und unbekannte Blattnamen bleiben unberührt.
    workbook["Übersicht"].cell(row=1, column=5, value="fremd")
    assert ensure_tutor_llm_headers(workbook, "tutor-b") == []

    # Fremder Titel in E1 ist ein Fehler (kein Überschreiben von Nutzerinhalten).
    workbook["R01"].cell(row=1, column=5, value="fremd")
    with pytest.raises(CorpusError, match="unerwartete Inhalte"):
        ensure_tutor_llm_headers(workbook, "tutor-b")
    workbook["R01"].cell(row=1, column=5).value = None
    # Wert ohne Titel ebenfalls.
    workbook["R01"].cell(row=2, column=5).value = "eigene Notiz"
    with pytest.raises(CorpusError, match="unerwartete Inhalte"):
        ensure_tutor_llm_headers(workbook, "tutor-b")


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_legacy_model_titles_are_renamed():
    workbook = _model_header_workbook(Path("unused.xlsx"))
    sheet = workbook["R01"]
    sheet.cell(row=1, column=6, value=LEGACY_JUDGE_LLM_TITLE)
    sheet.cell(row=2, column=6, value="alter-judge")
    sheet.cell(row=1, column=7, value="Evaluations Systempromt")
    sheet.cell(row=2, column=7, value="alter-systemprompt")
    sheet.cell(row=1, column=8, value=LEGACY_JUDGE_USERPROMPT_TITLE)
    changed = ensure_tutor_llm_headers(workbook, "tutor-a")
    assert changed == ["R01"]
    assert sheet.cell(row=1, column=6).value == JUDGE_LLM_TITLE
    assert sheet.cell(row=1, column=7).value == JUDGE_PROMPT_TITLE
    assert sheet.cell(row=1, column=8).value == JUDGE_USERPROMPT_TITLE
    # Werte bleiben stehen (Bewertungen aelterer Judge-Pässe bleiben belegt).
    assert sheet.cell(row=2, column=6).value == "alter-judge"
    assert sheet.cell(row=2, column=7).value == "alter-systemprompt"
    # Auch der unmittelbar fruehere Titel ("Judge Systempromt") wird umbenannt.
    sheet.cell(row=1, column=7, value="Judge Systempromt")
    assert ensure_tutor_llm_headers(workbook, "tutor-a") == ["R01"]
    assert sheet.cell(row=1, column=7).value == JUDGE_PROMPT_TITLE
    # Fremde Titel bleiben ein Fehler.
    sheet.cell(row=1, column=7, value="fremd")
    with pytest.raises(CorpusError, match="unerwartete Inhalte"):
        ensure_tutor_llm_headers(workbook, "tutor-a")


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_judge_llm_header_is_per_sheet():
    workbook = _model_header_workbook(Path("unused.xlsx"))
    workbook.create_sheet("R02")
    assert ensure_tutor_llm_headers(workbook, "tutor-a") == ["R01", "R02"]
    # Eintrag nur für genau ein Blatt — niemals für alle gleichzeitig.
    assert ensure_judge_llm_header(workbook, "R01", "judge-a") is True
    sheet = workbook["R01"]
    assert sheet.cell(row=1, column=6).value == JUDGE_LLM_TITLE
    assert sheet.cell(row=2, column=6).value == "judge-a"
    assert workbook["R02"].cell(row=2, column=6).value is None
    # Idempotent; abweichender beobachteter Alias aktualisiert das Blatt.
    assert ensure_judge_llm_header(workbook, "R01", "judge-a") is False
    assert ensure_judge_llm_header(workbook, "R01", "judge-b") is True
    assert sheet.cell(row=2, column=6).value == "judge-b"
    # Mehrere Judge-Modelle koennen nebeneinander je Blatt existieren.
    assert ensure_judge_llm_header(workbook, "R02", "judge-a") is True
    assert workbook["R02"].cell(row=2, column=6).value == "judge-a"
    assert sheet.cell(row=2, column=6).value == "judge-b"
    # Alter Titel wird beim Einzelschreibzugriff umbenannt.
    workbook["R02"].cell(row=1, column=6, value=LEGACY_JUDGE_LLM_TITLE)
    assert ensure_judge_llm_header(workbook, "R02", "judge-a") is True
    assert workbook["R02"].cell(row=1, column=6).value == JUDGE_LLM_TITLE
    # Unbekanntes Blatt ist ein Fehler.
    with pytest.raises(CorpusError, match="Blatt nicht gefunden"):
        ensure_judge_llm_header(workbook, "R09", "judge-a")
    # Fremder Titel in F1 ist ein Fehler.
    sheet.cell(row=1, column=6, value="fremd")
    with pytest.raises(CorpusError, match="unerwartete Inhalte"):
        ensure_judge_llm_header(workbook, "R01", "judge-b")


def test_configured_model_names_reads_app_config(monkeypatch):
    from app import config

    monkeypatch.setattr(config, "TUTOR_LLM_MODEL", "cfg-tutor-alias")
    monkeypatch.setattr(config, "EVALUATION_JUDGE_LLM", "cfg-judge-alias")
    assert configured_model_names() == ("cfg-tutor-alias", "cfg-judge-alias")

    monkeypatch.setattr(config, "EVALUATION_JUDGE_LLM", "   ")
    tutor, judge = configured_model_names()
    assert tutor == "cfg-tutor-alias"
    assert judge is None
