"""Offline-Tests für evaluation/judge_experiment.py und die Judge-Erweiterungen.

Alle Workbooks werden synthetisch im Temp-Ordner erzeugt (keine Vorlage, keine
realen Mappen). LLM- und Provider-Aufrufe sind durch Fakes ersetzt.
"""

import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from app import config
from app.schemas import ContextOptions
from evaluation import judge_experiment as ex
from evaluation import judge
from evaluation.extract_summary import extract_overview_values
from evaluation.judge_export import TUTOR_LLM_TITLE
from app.schemas import MANUAL_SCALE_RULE_ID

REPO_CODE = Path(__file__).resolve().parents[1]
TASK = REPO_CODE / "tasks" / "ableitung_kettenregel_cos_002.json"
HYPOTHESES = REPO_CODE.parent / "docs" / "eval" / "kettenregel_klausur2_wise25_26" / "hypothesen.json"
QUESTION = "Gegeben ist die Funktion f(x)=cos(x^2+1). Bestimmen Sie f'(x)."
SYSTEM_PROMPT = (
    "Du bist ein Mathematik-Tutor.\n\n"
    "AKTUELLE HILFESTUFE:\n0 - Diagnose\n\nZIEL:\nZiel\n\nERLAUBT:\n- a\n\nNICHT ERLAUBT:\n- b\n\n"
    "ALLGEMEINE REGELN:\n- STACK ist massgeblich.\n- Verwende hoechstens 60 Woerter.\n"
    "- Formuliere in der Diagnosephase genau eine kurze diagnostische Frage zum Verstaendnis oder bisherigen Vorgehen.\n"
    "- Gib ausschliesslich den Tutorhinweis aus."
)


# --------------------------------------------------------------------------
# Synthetische Vorlage (Layout wie vorlage_neue_runde.xlsx, nur die Felder, die gelesen werden)
# --------------------------------------------------------------------------

def make_template(path: Path, *, answers=None, statuses=None, nonstandard=None, empty_sheet=True) -> Path:
    answers = answers or {"R01": "f'(x)=-sin(x^2+1)*2*x", "R02": "f'(x)=-2*x*sin(x^2+1)"}
    statuses = statuses or {"R01": "Falsch", "R02": "Richtig"}
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    overview = workbook.create_sheet("Übersicht")
    overview.cell(row=1, column=2, value="Blatt")
    overview.cell(row=1, column=3, value="Antwort")
    overview.cell(row=1, column=4, value="Status")
    overview.cell(row=1, column=5, value="Punkte")
    sheet_names = list(answers) + (["R03"] if empty_sheet else [])
    for index, name in enumerate(sheet_names, start=2):
        overview.cell(row=index, column=2, value=name)
        overview.cell(row=index, column=3, value=answers.get(name, ""))
        overview.cell(row=index, column=4, value=statuses.get(name, "Nicht beantwortet"))
    standard_json = json.dumps(ex.STANDARD_CONTEXT, indent=2, ensure_ascii=False)
    for name in sheet_names:
        ws = workbook.create_sheet(name)
        ws.cell(row=1, column=1, value="Aufgabe")
        ws.cell(row=2, column=1, value=QUESTION)
        ws.cell(row=2, column=2, value=answers.get(name) or None)
        ws.cell(row=2, column=3, value=(nonstandard or {}).get(name, standard_json))
        ws.cell(row=6, column=1, value="Hilfestufe")
        ws.cell(row=6, column=2, value="Hilfestufen Promt")
        ws.cell(row=6, column=3, value="LLM Tutor Antwort")
        ws.cell(row=6, column=4, value="Token (geschätzt)")
        ws.cell(row=6, column=5, value="Bewertung (0-5)")
        ws.cell(row=6, column=6, value="Grund")
        for offset, level in enumerate(range(5)):
            ws.cell(row=7 + offset, column=1, value=level)
    workbook.save(path)
    return path


def sheet_cell(path: Path, sheet: str, row: int, column: int):
    workbook = openpyxl.load_workbook(path)
    try:
        return workbook[sheet].cell(row=row, column=column).value
    finally:
        workbook.close()


@pytest.fixture
def runs_root(tmp_path, monkeypatch):
    root = tmp_path / "runs"
    monkeypatch.setenv("TUTOR_EVALUATION_RUNS", str(root))
    return root


@pytest.fixture
def template(tmp_path):
    return make_template(tmp_path / "vorlage.xlsx")


def init(template_path, experiment_id="exp-test-001", **kwargs):
    options = dict(
        template_path=template_path, task_path=TASK, hypotheses_path=HYPOTHESES,
        tutor_model="", levels=(0,), sheets=(),
    )
    options.update(kwargs)
    return ex.init_experiment(experiment_id, **options)


# --------------------------------------------------------------------------
# Experiment-ID, Pfade
# --------------------------------------------------------------------------

@pytest.mark.parametrize("value", ["", "../x", "a b", "-x", "x" * 101, "ä"])
def test_invalid_experiment_ids_are_rejected(value):
    with pytest.raises(ex.ExperimentError, match="EXPERIMENT_ID"):
        ex.validate_experiment_id(value)


def test_runs_root_respects_environment(runs_root):
    assert ex.experiment_dir("exp-a") == runs_root / "manual" / "exp-a"


# --------------------------------------------------------------------------
# Vorlage: Trockenlauf, Standardisierung, strikte Prüfung
# --------------------------------------------------------------------------

def test_normalize_dry_run_reports_changes_and_writes_nothing(tmp_path):
    path = make_template(
        tmp_path / "v.xlsx",
        nonstandard={"R01": json.dumps({"include_score": True}), "R02": "garbage"},
    )
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    result = ex.normalize_template(path, write=False)
    assert result["written"] is False
    assert {change["zelle"] for change in result["changes"]} >= {"C2"}
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_normalize_write_is_idempotent_and_keeps_answers_outputs_and_overview(tmp_path):
    path = make_template(tmp_path / "v.xlsx", nonstandard={"R01": json.dumps({"include_score": True})})
    backups = tmp_path / "backups"
    first = ex.normalize_template(path, write=True, backup_dir=backups)
    assert first["written"] is True
    assert len(list(backups.glob("v.backup-*.xlsx"))) == 1
    assert sheet_cell(path, "R01", 2, 3) == json.dumps(ex.STANDARD_CONTEXT, indent=2, ensure_ascii=False)
    assert sheet_cell(path, "R03", 6, 1) == "Hilfestufe"
    assert sheet_cell(path, "R01", 2, 2) == "f'(x)=-sin(x^2+1)*2*x"  # Antwort unverändert
    assert sheet_cell(path, "R01", 7, 3) is None  # Ausgabezellen bleiben leer
    assert sheet_cell(path, "Übersicht", 2, 4) == "Falsch"
    second = ex.normalize_template(path, write=True, backup_dir=backups)
    assert second["changes"] == []
    assert second["written"] is False
    assert len(list(backups.glob("v.backup-*.xlsx"))) == 1


def test_init_rejects_nonstandard_template_and_names_sheets(runs_root, tmp_path):
    path = make_template(tmp_path / "v.xlsx", nonstandard={"R02": json.dumps({"include_score": True})})
    with pytest.raises(ex.ExperimentError, match="R02"):
        init(path)
    assert not (runs_root / "manual" / "exp-test-001").exists()


def test_init_rejects_inconsistent_overview_status(runs_root, tmp_path):
    path = make_template(tmp_path / "v.xlsx", statuses={"R01": "Vielleicht", "R02": "Richtig"})
    with pytest.raises(ex.ExperimentError, match="unbekannter STACK-Status"):
        init(path)


# --------------------------------------------------------------------------
# Reparatur alter/defekter Mappen (repair_workbook; Befunde I-01…I-04, F10)
# --------------------------------------------------------------------------

def make_legacy_workbook(path: Path) -> Path:
    """Kopie des alten Realrunden-Mustands: Diagnose-Flag ohne Klammern (R01),
    leerer Versuch mit fremder Aufgabe und ohne Kontextflags (R03), Leerzeichen in A6 (R02)."""
    workbook = openpyxl.load_workbook(
        make_template(
            path,
            nonstandard={
                "R01": '"include_question_text": true,\n"include_student_answer": true,\n'
                       '"include_diagnosis_code": true',
            },
        )
    )
    workbook["R02"].cell(row=6, column=1, value="Hilfestufe ")
    workbook["R03"].cell(row=2, column=1, value="Andere Aufgabe f(x)=-5*exp(x^2-2*exp(x))")
    workbook["R03"].cell(row=2, column=3).value = None  # openpyxl: cell(value=None) setzt nicht
    workbook.save(path)
    return path


def test_repair_workbook_dry_run_reports_and_writes_nothing(tmp_path):
    path = make_legacy_workbook(tmp_path / "m.xlsx")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    result = ex.repair_workbook(path, write=False)
    assert result["written"] is False
    assert result["vorher"]["nonstandard"] == ["R01"]
    cells = {change["blatt"] + "!" + change["zelle"] for change in result["normalisierung"]["changes"]}
    assert cells == {"R01!C2", "R02!A6", "R03!A2", "R03!C2"}
    assert result["spiegelformeln"] is None
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_repair_workbook_write_standardizes_installs_mirrors_and_verifies(tmp_path):
    path = make_legacy_workbook(tmp_path / "m.xlsx")
    backups = tmp_path / "backups"
    result = ex.repair_workbook(path, write=True, backup_dir=backups)
    assert result["written"] is True
    assert result["nachher"]["nonstandard"] == []
    assert result["nachher"]["konsistenz"] == []
    standard = json.dumps(ex.STANDARD_CONTEXT, indent=2, ensure_ascii=False)
    assert sheet_cell(path, "R01", 2, 3) == standard
    assert sheet_cell(path, "R03", 2, 3) == standard
    assert sheet_cell(path, "R03", 2, 1) == QUESTION  # Aufgabentext leerer Versuch
    assert sheet_cell(path, "R02", 6, 1) == "Hilfestufe"  # Leerzeichen entfernt
    assert sheet_cell(path, "R01", 7, 5) == ex.MIRROR_FORMULA.format(column="M", row=2)
    assert sheet_cell(path, "R01", 7, 6) == ex.MIRROR_FORMULA.format(column="N", row=2)
    assert sheet_cell(path, "R01", 2, 2) == "f'(x)=-sin(x^2+1)*2*x"  # Antworten bleiben
    assert sheet_cell(path, "R01", 7, 3) is None  # Ausgabezellen bleiben leer
    assert len(list(backups.glob("m.backup-*.xlsx"))) >= 1

    before = hashlib.sha256(path.read_bytes()).hexdigest()
    second = ex.repair_workbook(path, write=True, backup_dir=backups)
    assert second["vorher"]["nonstandard"] == []
    assert second["normalisierung"]["changes"] == []
    assert second["spiegelformeln"]["formulas_set"] == 0
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_repair_reports_consistency_problems_without_blocking(tmp_path):
    path = make_legacy_workbook(tmp_path / "m.xlsx")
    workbook = openpyxl.load_workbook(path)
    workbook["Übersicht"].cell(row=2, column=4, value="Unbekannt")
    workbook.save(path)
    result = ex.repair_workbook(path, write=True, backup_dir=tmp_path / "backups")
    assert result["nachher"]["nonstandard"] == []
    assert any("unbekannter STACK-Status" in problem for problem in result["nachher"]["konsistenz"])


def test_repair_workbook_requires_file(tmp_path):
    with pytest.raises(ex.ExperimentError, match="Arbeitsmappe nicht gefunden"):
        ex.repair_workbook(tmp_path / "missing.xlsx")


# --------------------------------------------------------------------------
# Experiment anlegen und fortsetzen
# --------------------------------------------------------------------------

def test_init_creates_copy_manifest_and_leaves_template_untouched(runs_root, template):
    before = hashlib.sha256(template.read_bytes()).hexdigest()
    info = init(template, tutor_model="tutor-x", levels=(0, 1))
    directory = Path(info["directory"])
    assert info["created"] is True
    assert (directory / "workbook.xlsx").is_file()
    assert (directory / "backups").is_dir()
    assert hashlib.sha256(template.read_bytes()).hexdigest() == before
    manifest = ex.load_manifest(directory)
    assert manifest.selection.sheets == ["R01", "R02"]
    assert manifest.selection.levels == [0, 1]
    assert manifest.requested.tutor_model == "tutor-x"
    assert manifest.observed.config_sha256 is None
    assert sheet_cell(directory / "workbook.xlsx", "R01", 1, 5) == TUTOR_LLM_TITLE
    assert sheet_cell(directory / "workbook.xlsx", "R01", 2, 5) is None  # E2 erst im Tutor-Lauf
    assert sheet_cell(directory / "workbook.xlsx", "R01", 6, 4) == ex.TOKEN_HEADER_ESTIMATED


def test_resume_with_same_identity_is_accepted_and_updates_description(runs_root, template):
    init(template, description="erste Fassung")
    info = init(template, description="geänderte Beschreibung")
    assert info["created"] is False
    assert ex.load_manifest(Path(info["directory"])).description == "geänderte Beschreibung"


@pytest.mark.parametrize("change", [
    {"levels": (0, 2)},
    {"tutor_model": "other-model"},
    {"sheets": ("R01",)},
])
def test_resume_rejects_changed_selection_or_model(runs_root, template, change):
    init(template)
    with pytest.raises(ex.ExperimentError, match="neue EXPERIMENT_ID"):
        init(template, **change)


def test_resume_rejects_changed_task_file(runs_root, template, tmp_path):
    init(template)
    other_task = tmp_path / "task.json"
    other_task.write_text(TASK.read_text(encoding="utf-8") + "\n ", encoding="utf-8")
    with pytest.raises(ex.ExperimentError, match="Aufgaben-Hash"):
        init(template, task_path=other_task)


def test_template_is_never_written_by_init_or_rounds(runs_root, template):
    before = hashlib.sha256(template.read_bytes()).hexdigest()
    info = init(template)
    ex.run_judge_round(Path(info["directory"]), base_url="http://x", execute_live=False)
    assert hashlib.sha256(template.read_bytes()).hexdigest() == before


# --------------------------------------------------------------------------
# Plan und Prompt-Split
# --------------------------------------------------------------------------

def test_plan_rows_statuses(runs_root, template):
    info = init(template, levels=(0,))
    sheets = ex.read_sheets(openpyxl.load_workbook(Path(info["directory"]) / "workbook.xlsx"))
    rows = ex.plan_tutor_rows(sheets, ["R01"], [0, 7], replace=False)
    assert {(row["stufe"], row["status"]) for row in rows} == {(0, "senden"), (7, "fehlende_stufenzeile")}
    sheets["R01"]["levels"][0]["answer_filled"] = True
    rows = ex.plan_tutor_rows(sheets, ["R01"], [0], replace=False)
    assert rows[0]["status"] == "übersprungen_gefüllt"
    rows = ex.plan_tutor_rows(sheets, ["R01"], [0], replace=True)
    assert rows[0]["status"] == "senden"
    rows = ex.plan_tutor_rows(sheets, ["R03"], [0], replace=False)
    assert rows[0]["status"] == "übersprungen_leer"


@pytest.mark.parametrize("level", [0, 1, 2, 3, 4])
def test_split_matches_real_prompt_builder(prompt_builder, stack_context, monkeypatch, level):
    # Vertragstest gegen den echten PromptBuilder (Stufen 0..4).
    monkeypatch.setattr(config, "TUTOR_EXTRA_RULES", {
        "all": ["Allgemeine Zusatzregel."], "0": ["Nur Stufe null."]
    })
    system = prompt_builder.build_messages(
        stack=stack_context, hint_level=level, options=ContextOptions(), history=[]
    )[0]["content"]
    base, level_text = ex.split_system_prompt(system, level, config.TUTOR_EXTRA_RULES)
    assert "AKTUELLE HILFESTUFE" not in base
    assert "ALLGEMEINE REGELN:" in base
    assert "Allgemeine Zusatzregel." in base
    assert ("Nur Stufe null." in level_text) == (level == 0)
    assert ("Nur Stufe null." in base) is False
    assert ("Verwende hoechstens" in level_text) == config.TUTOR_ENFORCE_WORD_LIMIT
    assert ("diagnostische Frage" in level_text) == (level == 0)
    expected_name = prompt_builder.hint_policy.get(level)["name"]
    assert expected_name in level_text


def test_base_prompt_is_identical_across_levels(prompt_builder, stack_context, monkeypatch):
    monkeypatch.setattr(config, "TUTOR_EXTRA_RULES", {"all": ["Allgemein."]})
    bases = set()
    for level in range(5):
        system = prompt_builder.build_messages(
            stack=stack_context, hint_level=level, options=ContextOptions(), history=[]
        )[0]["content"]
        base, _ = ex.split_system_prompt(system, level, config.TUTOR_EXTRA_RULES)
        bases.add(base)
    assert len(bases) == 1


def test_split_without_markers_keeps_everything_as_base():
    base, level_text = ex.split_system_prompt("Nur ein Satz.", 3, {})
    assert base == "Nur ein Satz." and level_text is None
    assert ex.split_system_prompt(None, 0, {}) == (None, None)


# --------------------------------------------------------------------------
# Tutor-Runde (gemockter Transport)
# --------------------------------------------------------------------------

HEALTH = {"config_sha256": "abc", "default_model": "tutor-alias", "hint_policy": {"0": {"name": "x"}}}


def tutor_body(hint="Denke an die Kettenregel.", model="tutor-alias", config_sha="abc", extra=None):
    system = SYSTEM_PROMPT
    for rules in (extra or {}).values():
        system += "".join("\n- " + rule for rule in rules)
    return {
        "hint": hint,
        "model": model,
        "chat_id": "00000000-0000-4000-8000-000000000001",
        "config_sha256": config_sha,
        "hint_policy": {"0": {"name": "Diagnose"}},
        "prompt_messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": "<student_answer>x</student_answer>"},
        ],
        "configuration": {"tutor_rules": {"extra_rules": extra or {}}},
    }


class FakeTutor:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls = []

    def get(self, url, timeout):
        return 200, dict(HEALTH), None

    def post(self, url, payload, timeout):
        self.calls.append(payload)
        if self.responses:
            item = self.responses.pop(0)
            return item
        return 200, tutor_body(), None


def run_round(directory, post, **kwargs):
    options = dict(base_url="http://tutor.test", execute_live=True, confirm_isolated_tutor=True,
                   post=post, get=FakeTutor().get, make_backup=True)
    options.update(kwargs)
    return ex.run_tutor_round(directory, **options)


def test_tutor_round_refuses_without_gates(runs_root, template):
    directory = Path(init(template)["directory"])
    with pytest.raises(ex.ExperimentError, match="execute_live"):
        ex.run_tutor_round(directory, base_url="http://x", execute_live=False, confirm_isolated_tutor=True)
    with pytest.raises(ex.ExperimentError, match="CONFIRM_ISOLATED_TUTOR"):
        ex.run_tutor_round(directory, base_url="http://x", execute_live=True, confirm_isolated_tutor=False)


def test_tutor_round_writes_answers_logs_and_one_backup(runs_root, template):
    info = init(template, levels=(0, 1), tutor_model="")
    directory = Path(info["directory"])
    fake = FakeTutor()
    before_ratings = (sheet_cell(directory / "workbook.xlsx", "R01", 7, 5),
                      sheet_cell(directory / "workbook.xlsx", "R01", 7, 6))
    summary = run_round(directory, fake.post, levels=[0, 1], get=fake.get)
    assert summary["abbruch"] is None
    assert summary["geschrieben"] == 4
    assert summary["tutor_modell"] == "tutor-alias"
    workbook = directory / "workbook.xlsx"
    assert sheet_cell(workbook, "R01", 7, 3) == "Denke an die Kettenregel."
    assert sheet_cell(workbook, "R01", 7, 4) == ex.estimate_tokens("Denke an die Kettenregel.")
    assert sheet_cell(workbook, "R01", 2, 5) == "tutor-alias"  # E2 je Blatt
    assert sheet_cell(workbook, "R01", 2, 4) is not None  # D2 Basisprompt
    assert "AKTUELLE" not in sheet_cell(workbook, "R01", 2, 4)
    assert "diagnostische Frage" in sheet_cell(workbook, "R01", 7, 2)
    assert (sheet_cell(workbook, "R01", 7, 5), sheet_cell(workbook, "R01", 7, 6)) == before_ratings
    lines = (directory / "tutor_responses.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4
    first = json.loads(lines[0])
    assert first["response"]["prompt_messages"][0]["role"] == "system"
    assert first["tokens_measured_total"] is None
    assert len(list((directory / "backups").glob("workbook.backup-*.xlsx"))) == 1
    with (directory / "tutor_log.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    assert [row["outcome"] for row in rows] == ["written"] * 4


def test_tutor_round_skips_filled_and_empty_sheets(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    workbook_path = directory / "workbook.xlsx"
    workbook = openpyxl.load_workbook(workbook_path)
    workbook["R01"].cell(row=7, column=3, value="bereits vorhanden")
    workbook.save(workbook_path)
    fake = FakeTutor()
    summary = run_round(directory, fake.post, get=fake.get)
    assert summary["geschrieben"] == 1  # nur R02; R01 gefüllt, R03 leer nicht im Plan
    assert len(fake.calls) == 1
    assert fake.calls[0]["stack"]["student_answer"] == "f'(x)=-2*x*sin(x^2+1)"
    assert sheet_cell(workbook_path, "R01", 7, 3) == "bereits vorhanden"


def test_rate_limit_aborts_after_first_request(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor(responses=[(429, None, None), (200, tutor_body(), None)])
    summary = run_round(directory, fake.post, get=fake.get)
    assert summary["abbruch"] == "rate_limited"
    assert len(fake.calls) == 1
    assert summary["geschrieben"] == 0


def test_consecutive_errors_abort_after_three(runs_root, template):
    directory = Path(init(template, levels=(0, 1, 2))["directory"])
    fake = FakeTutor(responses=[(500, None, None)] * 6)
    summary = run_round(directory, fake.post, get=fake.get)
    assert summary["abbruch"] == "consecutive_errors"
    assert len(fake.calls) == 3
    assert summary["fehler"] == 3


def test_transport_failure_aborts_without_writing(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor(responses=[(None, None, "timeout")])
    summary = run_round(directory, fake.post, get=fake.get)
    assert summary["abbruch"] == "transport"
    assert summary["geschrieben"] == 0
    assert sheet_cell(directory / "workbook.xlsx", "R01", 7, 3) is None


def test_alias_conflict_stops_before_second_write(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor(responses=[
        (200, tutor_body(model="tutor-alias"), None),
        (200, tutor_body(model="other-alias"), None),
    ])
    summary = run_round(directory, fake.post, get=fake.get)
    assert summary["abbruch"] == "alias_conflict"
    assert summary["geschrieben"] == 1
    assert sheet_cell(directory / "workbook.xlsx", "R02", 2, 5) is None


def test_config_drift_blocks_before_any_write(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor(responses=[(200, tutor_body(config_sha="other"), None)])
    summary = run_round(directory, fake.post, get=fake.get)
    assert summary["abbruch"] == "config_drift"
    assert summary["geschrieben"] == 0
    assert sheet_cell(directory / "workbook.xlsx", "R01", 7, 3) is None


def test_health_drift_against_manifest_blocks_before_post(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    manifest = ex.load_manifest(directory)
    manifest.observed.config_sha256 = "frueher"
    ex.write_manifest(directory, manifest)
    fake = FakeTutor()
    with pytest.raises(ex.ExperimentError, match="Konfigurationsdrift"):
        run_round(directory, fake.post, get=fake.get)
    assert fake.calls == []


def test_extra_rules_appear_in_stage_column_only_for_their_level(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    extra = {"all": ["Allgemein."], "0": ["Nur null."]}
    fake = FakeTutor(responses=[(200, tutor_body(extra=extra), None), (200, tutor_body(extra=extra), None)])
    run_round(directory, fake.post, get=fake.get)
    stage_text = sheet_cell(directory / "workbook.xlsx", "R01", 7, 2)
    base_text = sheet_cell(directory / "workbook.xlsx", "R01", 2, 4)
    assert "Nur null." in stage_text
    assert "Allgemein." in base_text and "Nur null." not in base_text


# --------------------------------------------------------------------------
# Judge (Erweiterungen in judge.py)
# --------------------------------------------------------------------------

def _policy():
    return {str(level): {"name": "n", "goal": "g", "max_words": 60} for level in range(5)}


JUDGE_CONFIG = {
    "config_sha256": "abc",
    "manual_judge_rule_id": MANUAL_SCALE_RULE_ID,
    "judge_model": "judge-alias",
    "judge_parameters": {"max_tokens": 3000},
    "configuration": {
        "hint_policy": _policy(),
        "generation": {"model": "tutor-alias"},
        "tutor_rules": {"diagnosis_mode": "provided", "ask_activating_question": True,
                        "hide_hint_level": True, "enforce_word_limit": True},
    },
}


def judge_transport(posts, config_body=None, judge_alias="judge-alias",
                    config_revision=None, response_revision=None):
    def transport(method, url, payload, timeout):
        if method == "GET" and url.endswith("/api/evaluation/config"):
            body = dict(config_body or JUDGE_CONFIG)
            if config_revision is not None:
                body["prompt_revision"] = config_revision
            return 200, body, None, ""
        posts.append(payload)
        response = {
            "manual_judgement": {"bewertung": 4, "begruendung": "Begruendung"},
            "judge_model": judge_alias,
            "config_sha256": (config_body or JUDGE_CONFIG)["config_sha256"],
            "manual_judge_rule_id": MANUAL_SCALE_RULE_ID,
            "prompt_messages": [{"role": "system", "content": "JUDGE"}, {"role": "user", "content": "U"}],
        }
        if response_revision is not None:
            response["prompt_revision"] = response_revision
        return 200, response, None, ""
    return transport


def _prefill_hints(path, values):
    workbook = openpyxl.load_workbook(path)
    for (sheet, row), hint in values.items():
        workbook[sheet].cell(row=row, column=3, value=hint)
    workbook.save(path)


def test_judge_payload_default_is_unchanged_and_new_fields_are_optional():
    target = {"sheet": "R01", "level": 0, "question_text": "q", "student_answer": "a", "hint": "h",
              "context_options": {"include_question_text": True}}
    reference = {"reference_answer": "r", "equivalent_forms": []}
    payload = judge.build_judge_payload(target, {"name": "n"}, reference, None, None,
                                        rubric=MANUAL_SCALE_RULE_ID)
    assert payload["generator_rule_settings"] is None
    assert "judge_model" not in payload
    with_new = judge.build_judge_payload(
        target, {"name": "n"}, reference, None, None,
        generator_rule_settings={"diagnosis_mode": "provided"}, judge_model="judge-x",
        rubric=MANUAL_SCALE_RULE_ID,
    )
    assert with_new["judge_model"] == "judge-x"
    assert with_new["generator_rule_settings"] == {"diagnosis_mode": "provided"}


def test_judge_round_sends_model_and_rule_settings_and_writes_ratings(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    _prefill_hints(directory / "workbook.xlsx", {("R01", 7): "Hinweis eins", ("R02", 7): "Hinweis zwei"})
    posts = []
    result = ex.run_judge_round(
        directory, base_url="http://judge.test", execute_live=True, judge_model="judge-alias",
        transport=judge_transport(posts), make_backup=True,
    )
    assert result["written"] == 2
    assert all(post["judge_model"] == "judge-alias" for post in posts)
    assert posts[0]["generator_rule_settings"]["hide_hint_level"] is True
    assert sheet_cell(directory / "workbook.xlsx", "R01", 7, 7) == 4
    assert sheet_cell(directory / "workbook.xlsx", "R01", 2, 5) is None  # Judge schreibt E2 nie
    assert sheet_cell(directory / "workbook.xlsx", "R01", 2, 6) == "judge-alias"
    manifest = ex.load_manifest(directory)
    assert manifest.observed.config_sha256 == "abc"


def test_judge_round_offline_is_read_only(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    workbook_path = directory / "workbook.xlsx"
    before = hashlib.sha256(workbook_path.read_bytes()).hexdigest()
    result = ex.run_judge_round(directory, base_url="http://x", execute_live=False, judge_model="judge-alias")
    assert result["mode"] == "offline"
    assert hashlib.sha256(workbook_path.read_bytes()).hexdigest() == before
    assert not list((directory / "backups").glob("*"))


def test_judge_backup_is_created_once_for_many_writes(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    _prefill_hints(directory / "workbook.xlsx", {("R01", 7): "a", ("R02", 7): "b"})
    ex.run_judge_round(directory, base_url="http://judge.test", execute_live=True, judge_model="judge-alias",
                       transport=judge_transport([]), make_backup=True)
    assert len(list((directory / "backups").glob("workbook.backup-*.xlsx"))) == 1


def test_judge_rejects_low_max_tokens_before_any_write(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    _prefill_hints(directory / "workbook.xlsx", {("R01", 7): "a"})
    workbook_path = directory / "workbook.xlsx"
    before = hashlib.sha256(workbook_path.read_bytes()).hexdigest()
    low = dict(JUDGE_CONFIG, judge_parameters={"max_tokens": 1200})
    posts = []
    with pytest.raises(judge.JudgeError, match="I-15"):
        ex.run_judge_round(directory, base_url="http://judge.test", execute_live=True,
                           judge_model="judge-alias", transport=judge_transport(posts, low))
    assert posts == []
    assert hashlib.sha256(workbook_path.read_bytes()).hexdigest() == before


def test_judge_drift_blocks_before_any_write(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    manifest = ex.load_manifest(directory)
    manifest.observed.config_sha256 = "frueher"
    ex.write_manifest(directory, manifest)
    _prefill_hints(directory / "workbook.xlsx", {("R01", 7): "a"})
    posts = []
    with pytest.raises(judge.JudgeError, match="Konfigurationsdrift"):
        ex.run_judge_round(directory, base_url="http://judge.test", execute_live=True,
                           judge_model="judge-alias", transport=judge_transport(posts))
    assert posts == []


def test_judge_without_any_model_is_refused(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    _prefill_hints(directory / "workbook.xlsx", {("R01", 7): "a"})
    config_body = dict(JUDGE_CONFIG, judge_model=None)
    with pytest.raises(judge.JudgeError, match="Kein Judge-Modell"):
        ex.run_judge_round(directory, base_url="http://judge.test", execute_live=True,
                           judge_model="", transport=judge_transport([], config_body))


# --------------------------------------------------------------------------
# Provider-Abgleich (nur CSV)
# --------------------------------------------------------------------------

def _ts(seconds_from_base):
    base = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)
    return base + timedelta(seconds=seconds_from_base)


def _attempt(seconds, *, usage=650, model="tutor-alias", status=200):
    return {"status": status, "usage_tok": usage, "model": model, "provider": "p",
            "cost_eur": 0.001, "request_id": "r", "time_utc": _ts(seconds).isoformat(), "_ts": _ts(seconds)}


def test_match_provider_attempts_rules():
    records = [
        {"ts": _ts(0), "blatt": "R01", "stufe": "0", "outcome": "written", "model": "tutor-alias"},
        {"ts": _ts(100), "blatt": "R02", "stufe": "0", "outcome": "written", "model": "tutor-alias"},
    ]
    attempts = [
        _attempt(1, usage=650),
        _attempt(101, usage=90, model="other"),   # Modell passt nicht -> nicht zuordnen
        _attempt(2, usage=10, status=500),         # Status != 200 -> ausgeschlossen
        _attempt(300, usage=None),                 # kein Tokenwert -> ausgeschlossen
    ]
    rows = ex.match_provider_attempts(attempts, records)
    assert len(rows) == 2
    first = next(row for row in rows if row["usage_tok"] == 650)
    assert first["matched_blatt"] == "R01" and first["model_abgleich"] == "ok"
    second = next(row for row in rows if row["usage_tok"] == 90)
    assert second["matched_blatt"] == "" and second["model_abgleich"] == "nicht_zugeordnet"


def test_each_log_record_matches_at_most_one_attempt():
    records = [{"ts": _ts(0), "blatt": "R01", "stufe": "0", "outcome": "written", "model": ""}]
    rows = ex.match_provider_attempts([_attempt(0.5, usage=1), _attempt(1.0, usage=2)], records)
    assert sum(1 for row in rows if row["matched_blatt"]) == 1


def test_missing_model_on_one_side_is_marked_unknown_not_ok():
    records = [{"ts": _ts(0), "blatt": "R01", "stufe": "0", "outcome": "written", "model": ""}]
    rows = ex.match_provider_attempts([_attempt(0, model="tutor-alias")], records)
    assert rows[0]["matched_blatt"] == "R01"
    assert rows[0]["model_abgleich"] == "unbekannt"


# --------------------------------------------------------------------------
# Provider-Abgleich: explizite Modellalias-Liste
# --------------------------------------------------------------------------

def test_provider_model_aliases_parse_pairs(tmp_path, monkeypatch):
    monkeypatch.setattr(ex, "CODE_DIR", tmp_path)  # nie das lokale .env lesen
    monkeypatch.setenv("PROVIDER_MODEL_ALIASES",
                       " qwen-4-35b:latest=qwen4-35b-a3b ; glm-5=glm-5.3-flash,")
    assert ex.provider_model_aliases() == {
        "qwen-4-35b:latest": "qwen4-35b-a3b",
        "glm-5": "glm-5.3-flash",
    }
    monkeypatch.delenv("PROVIDER_MODEL_ALIASES")
    assert ex.provider_model_aliases() == {}
    monkeypatch.setenv("PROVIDER_MODEL_ALIASES", " , ; ")
    assert ex.provider_model_aliases() == {}  # nur Trennzeichen: leer, nicht fehlerhaft


@pytest.mark.parametrize("raw", ["qwen-4-35b-a3b", "a=,=b"])
def test_provider_model_aliases_reject_malformed_pairs(monkeypatch, raw):
    monkeypatch.setenv("PROVIDER_MODEL_ALIASES", raw)
    with pytest.raises(ex.ExperimentError, match="PROVIDER_MODEL_ALIASES"):
        ex.provider_model_aliases()


def test_provider_model_aliases_environment_wins_over_dotenv(tmp_path, monkeypatch):
    monkeypatch.setenv("PROVIDER_MODEL_ALIASES", "a=x")
    (tmp_path / ".env").write_text('PROVIDER_MODEL_ALIASES="b=y"\n', encoding="utf-8")
    monkeypatch.setattr(ex, "CODE_DIR", tmp_path)
    assert ex.provider_model_aliases() == {"a": "x"}
    monkeypatch.delenv("PROVIDER_MODEL_ALIASES")
    assert ex.provider_model_aliases() == {"b": "y"}


def test_match_provider_attempts_accepts_explicit_alias_pair():
    records = [{"ts": _ts(0), "blatt": "R01", "stufe": "0", "outcome": "written",
                "model": "qwen-4-35b:latest"}]
    attempts = [_attempt(0, usage=650, model="qwen4-35b-a3b")]
    aliases = {"qwen-4-35b:latest": "qwen4-35b-a3b"}
    without = ex.match_provider_attempts(attempts, records)
    assert without[0]["matched_blatt"] == "" and without[0]["model_abgleich"] == "nicht_zugeordnet"
    rows = ex.match_provider_attempts(attempts, records, aliases)
    assert rows[0]["matched_blatt"] == "R01"
    assert rows[0]["matched_model"] == "qwen-4-35b:latest"
    assert rows[0]["model_abgleich"] == "alias"


def test_match_provider_attempts_normalizes_only_the_latest_tag():
    """Nur der Ollama-Standardtag `:latest` ist bedeutungslos und wird normalisiert."""
    records = [{"ts": _ts(0), "blatt": "R01", "stufe": "0", "outcome": "written",
                "model": "qwen-4-35b:latest"}]
    for model in ("qwen-4-35b", "qwen-4-35b:LATEST"):
        rows = ex.match_provider_attempts([_attempt(0, model=model)], records)
        assert rows[0]["matched_blatt"] == "R01" and rows[0]["model_abgleich"] == "ok"
    # Bedeutungsvolle Tags bleiben unterscheidbar (qwen3.6:27b ≠ qwen3.6:72b).
    records = [{"ts": _ts(0), "blatt": "R01", "stufe": "0", "outcome": "written",
                "model": "qwen3.6:27b"}]
    rows = ex.match_provider_attempts([_attempt(0, model="qwen3.6:72b")], records)
    assert rows[0]["matched_blatt"] == "" and rows[0]["model_abgleich"] == "nicht_zugeordnet"


def test_tutor_transfer_writes_measured_tokens_via_latest_tag(runs_root, template, monkeypatch):
    """Alias mit `:latest`-Tag gegen denselben Namen ohne Tag: ohne Alias-Liste zuordnen."""
    directory = Path(init(template, levels=(0,))["directory"])
    workbook_path = directory / "workbook.xlsx"
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    monkeypatch.setattr(ex, "provider_model_aliases", lambda: {})
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)

    def _tagged_attempt(sheet):
        attempt = _attempt_at_log(directory, sheet)
        attempt["model"] = attempt["model"] + ":latest"  # Management-API meldet denselben Namen mit Tag
        return attempt

    result = ex.run_provider_transfer(
        directory, source="tutor", execute_live=True,
        fetch=lambda url, token, rng, timeout: [_tagged_attempt("R01"), _tagged_attempt("R02")],
    )
    assert result["zugeordnet"] == 2 and result["modell_ok"] == 2 and result["modell_alias"] == 0
    assert result["excel_status"] == {"in_excel_geschrieben": 2}
    assert sheet_cell(workbook_path, "R01", 7, 4) == "650 (€0.000144)"


def test_alias_mapping_still_rejects_unknown_model_pairs():
    records = [{"ts": _ts(0), "blatt": "R01", "stufe": "0", "outcome": "written",
                "model": "qwen-4-35b:latest"}]
    rows = ex.match_provider_attempts([_attempt(0, model="gpt-other")],
                                      records, {"qwen-4-35b:latest": "qwen4-35b-a3b"})
    assert rows[0]["matched_blatt"] == "" and rows[0]["model_abgleich"] == "nicht_zugeordnet"


def test_tutor_transfer_writes_measured_tokens_via_alias_pair(runs_root, template, monkeypatch):
    """Provider-interner Name ≠ Tutor-Alias: Zuordnung nur über die Alias-Liste."""
    directory = Path(init(template, levels=(0,))["directory"])
    workbook_path = directory / "workbook.xlsx"
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    monkeypatch.setattr(ex, "provider_model_aliases",
                        lambda: {"tutor-alias": "provider-name"})
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)

    def _provider_named_attempt(sheet):
        attempt = _attempt_at_log(directory, sheet)
        attempt["model"] = "provider-name"  # interner Name der Management-API
        return attempt

    result = ex.run_provider_transfer(
        directory, source="tutor", execute_live=True,
        fetch=lambda url, token, rng, timeout: [
            _provider_named_attempt("R01"), _provider_named_attempt("R02")],
    )
    assert result["modell_aliases"] == ["tutor-alias=provider-name"]
    assert result["zugeordnet"] == 2 and result["modell_alias"] == 2 and result["modell_ok"] == 0
    assert result["excel_status"] == {"in_excel_geschrieben": 2}
    assert sheet_cell(workbook_path, "R01", 7, 4) == "650 (€0.000144)"
    assert sheet_cell(workbook_path, "R01", 6, 4) == ex.TOKEN_HEADER_MEASURED
    with (directory / "provider_usage_log.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    assert {row["model_abgleich"] for row in rows if row["matched_blatt"]} == {"alias"}


def test_read_tutor_log_keeps_only_written_rows_with_timestamp(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor(responses=[(200, tutor_body(), None), (500, None, None)])
    run_round(directory, fake.post, levels=[0], get=fake.get, sheets=["R01", "R02"])
    records = ex.read_provider_source_log(directory, "tutor")
    assert len(records) == 1
    assert records[0]["blatt"] == "R01" and records[0]["stufe"] == "0"
    assert records[0]["model"] == "tutor-alias"
    assert records[0]["ts"].tzinfo is not None


def test_tutor_round_log_rows_carry_timestamps(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    with (directory / "tutor_log.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    assert rows and all(row["timestamp_utc"] for row in rows)


def _write_judge_csv(directory, entries):
    from evaluation.judge import JUDGE_LOG_COLUMNS

    with (directory / "judge_log.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(JUDGE_LOG_COLUMNS)
        for entry in entries:
            writer.writerow([entry.get(column, "") for column in JUDGE_LOG_COLUMNS])


def _attempt_at_log(directory, sheet, *, usage=650, cost=0.000144):
    """Versuch genau zum Zeitstempel der 'written'-Zeile des Blatts (eindeutige Zuordnung)."""
    with (Path(directory) / "tutor_log.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    row = next(r for r in rows if r["blatt"] == sheet and r["outcome"] == "written")
    stamp = datetime.fromisoformat(row["timestamp_utc"])
    return {"status": 200, "usage_tok": usage, "model": row["model_returned"], "provider": "p",
            "cost_eur": cost, "request_id": "r", "time_utc": stamp.isoformat(), "_ts": stamp}


def _measured_attempt(seconds, *, usage=650, cost=0.000144, model="tutor-alias"):
    attempt = _attempt(seconds, usage=usage, model=model)
    attempt["cost_eur"] = cost
    attempt["_ts"] = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    return attempt


def test_measured_token_format_and_parse_roundtrip():
    assert ex.format_measured_tokens(650, 0.000144) == "650 (€0.000144)"
    assert ex.format_measured_tokens(650, None) == "650 (€–)"
    assert ex.parse_measured_tokens("650 (€0.000144)") == (650, 0.000144)
    assert ex.parse_measured_tokens("650 (€–)") == (650, None)
    assert ex.parse_measured_tokens(650) is None  # geschätzte Zahl ist keine gemessene Angabe
    assert ex.parse_measured_tokens("abc") is None


def test_provider_fetch_reports_auth_errors(monkeypatch):
    """HTTP 401/403 der Management-API bleiben explizite Fehler, nie gute Werte."""

    class _Resp:
        status_code = 401
        text = "Unauthorized"

        def json(self):
            return {"error": "Unauthorized"}

    monkeypatch.setattr("requests.get", lambda *args, **kwargs: _Resp())
    with pytest.raises(ex.ExperimentError, match="401"):
        ex.fetch_provider_attempts("https://prov.example/v1", "token", "24h")


def test_tutor_provider_transfer_overwrites_estimate_in_column_d(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    workbook_path = directory / "workbook.xlsx"
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    assert sheet_cell(workbook_path, "R01", 7, 4) == ex.estimate_tokens("Denke an die Kettenregel.")
    assert sheet_cell(workbook_path, "R01", 6, 4) == ex.TOKEN_HEADER_ESTIMATED
    ratings_before = (sheet_cell(workbook_path, "R01", 7, 5), sheet_cell(workbook_path, "R01", 7, 6))

    result = ex.run_provider_transfer(
        directory, source="tutor", execute_live=True,
        fetch=lambda url, token, rng, timeout: [_attempt_at_log(directory, "R01")],
    )
    assert result["zugeordnet"] == 1
    assert result["excel_status"] == {"in_excel_geschrieben": 1}
    assert sheet_cell(workbook_path, "R01", 7, 4) == "650 (€0.000144)"
    assert sheet_cell(workbook_path, "R01", 6, 4) == ex.TOKEN_HEADER_MEASURED
    assert (sheet_cell(workbook_path, "R01", 7, 5), sheet_cell(workbook_path, "R01", 7, 6)) == ratings_before
    assert sheet_cell(workbook_path, "R01", 7, 3) == "Denke an die Kettenregel."
    # Der geschätzte Wert bleibt im Antwortprotokoll erhalten.
    record = json.loads((directory / "tutor_responses.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert record["tokens_estimated_answer"] == ex.estimate_tokens("Denke an die Kettenregel.")
    assert record["tokens_measured_total"] is None
    assert len(list((directory / "backups").glob("workbook.backup-*.xlsx"))) == 1


def test_tutor_transfer_refuses_changed_answer_and_keeps_estimate(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    workbook_path = directory / "workbook.xlsx"
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    workbook = openpyxl.load_workbook(workbook_path)
    workbook["R01"].cell(row=7, column=3, value="ein anderer Text")
    workbook.save(workbook_path)
    result = ex.run_provider_transfer(
        directory, source="tutor", execute_live=True,
        fetch=lambda url, token, rng, timeout: [_attempt_at_log(directory, "R01")],
    )
    assert result["excel_status"] == {"antwort_geaendert": 1}
    assert sheet_cell(workbook_path, "R01", 7, 4) == ex.estimate_tokens("Denke an die Kettenregel.")


def test_provider_transfer_skips_rows_without_tutor_answer(runs_root, template, monkeypatch):
    """Gemessene Tokens landen nur in Stufenzeilen mit vorhandener Tutorantwort (Spalte C).

    Ein 'written'-Logeintrag kann aelter sein als der Mappenstand (z. B. nach
    Backup-Rueckkopie): ohne Antwortzelle bleibt die Zeile unberuehrt.
    """
    directory = Path(init(template, levels=(0,))["directory"])
    workbook_path = directory / "workbook.xlsx"
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    workbook = openpyxl.load_workbook(workbook_path)
    workbook["R01"].cell(row=7, column=3).value = None
    workbook.save(workbook_path)
    workbook.close()
    before = hashlib.sha256(workbook_path.read_bytes()).hexdigest()

    result = ex.run_provider_transfer(
        directory, source="tutor", execute_live=True,
        fetch=lambda url, token, rng, timeout: [_attempt_at_log(directory, "R01")],
    )
    assert result["zugeordnet"] == 1
    assert result["excel_status"] == {"keine_antwort": 1}
    assert hashlib.sha256(workbook_path.read_bytes()).hexdigest() == before
    assert sheet_cell(workbook_path, "R01", 6, 4) == ex.TOKEN_HEADER_ESTIMATED
    # Die alte Schaetzung bleibt stehen; ein Messwert wird nicht ueberschrieben.
    assert sheet_cell(workbook_path, "R01", 7, 4) == ex.estimate_tokens("Denke an die Kettenregel.")


def test_tutor_transfer_without_matches_leaves_workbook_untouched(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    workbook_path = directory / "workbook.xlsx"
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    before = hashlib.sha256(workbook_path.read_bytes()).hexdigest()
    result = ex.run_provider_transfer(
        directory, source="tutor", execute_live=True,
        fetch=lambda url, token, rng, timeout: [_measured_attempt(3600)],  # außerhalb des Fensters
    )
    assert result["zugeordnet"] == 0
    assert result["nicht_zugeordnet"] == 1
    assert hashlib.sha256(workbook_path.read_bytes()).hexdigest() == before


def test_provider_transfer_judge_writes_csv_only(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    workbook_path = directory / "workbook.xlsx"
    before = hashlib.sha256(workbook_path.read_bytes()).hexdigest()
    _write_judge_csv(directory, [
        {"timestamp_utc": _ts(0).isoformat(timespec="milliseconds"), "sheet": "R01", "level": 0,
         "outcome": "written", "judge_model": "judge-alias"},
        {"timestamp_utc": _ts(50).isoformat(timespec="milliseconds"), "sheet": "R02", "level": 0,
         "outcome": "alias_conflict", "judge_model": "judge-alias"},
    ])
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    result = ex.run_provider_transfer(
        directory, source="judge", execute_live=True,
        fetch=lambda url, token, rng, timeout: [_attempt(0.2, model="judge-alias"),
                                                _attempt(50.1, model="judge-alias")],
    )
    assert result["zugeordnet"] == 1  # nur 'written', alias_conflict nicht
    assert result["excel_status"] == {"–": 2}
    assert hashlib.sha256(workbook_path.read_bytes()).hexdigest() == before
    with (directory / "provider_usage_log.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    assert {row["quelle"] for row in rows} == {"judge"}
    assert sum(1 for row in rows if row["matched_blatt"]) == 1


def test_provider_log_replaces_only_the_same_source(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    _write_judge_csv(directory, [
        {"timestamp_utc": _ts(0).isoformat(timespec="milliseconds"), "sheet": "R01", "level": 0,
         "outcome": "written", "judge_model": "judge-alias"},
    ])
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fetch = lambda url, token, rng, timeout: [_attempt(0.1, model="judge-alias")]
    ex.run_provider_transfer(directory, source="judge", execute_live=True, fetch=fetch)
    ex.run_provider_transfer(directory, source="judge", execute_live=True, fetch=fetch)
    with (directory / "provider_usage_log.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    assert len(rows) == 1 and rows[0]["quelle"] == "judge"


def test_provider_transfer_refuses_without_live_gate_and_unknown_source(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    with pytest.raises(ex.ExperimentError, match="nur im Live"):
        ex.run_provider_transfer(directory, source="tutor", execute_live=False)
    with pytest.raises(ex.ExperimentError, match="Unbekannte Abgleichsquelle"):
        ex.run_provider_transfer(directory, source="both", execute_live=True)


def test_provider_transfer_without_credentials_is_explained_not_guessed(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    monkeypatch.setattr(ex, "provider_settings", lambda: (None, None, "fehlende Konfiguration: PROVIDER_MANAGEMENT_API_URL"))
    with pytest.raises(ex.ExperimentError, match="fehlende Konfiguration"):
        ex.run_provider_transfer(directory, source="tutor", execute_live=True)
    assert not (directory / "tutor_log.provider_usage.csv").exists()


# --------------------------------------------------------------------------
# Ergebnisse
# --------------------------------------------------------------------------

def test_results_keep_sources_separate_and_export(runs_root, template):
    import pandas as pd

    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    workbook_path = directory / "workbook.xlsx"
    workbook = openpyxl.load_workbook(workbook_path)
    workbook["R01"].cell(row=7, column=3, value="Hinweis")
    workbook["R01"].cell(row=7, column=5, value=2)       # Human
    workbook["R01"].cell(row=7, column=7, value=3)       # Judge
    workbook["R02"].cell(row=7, column=3, value="Hinweis")
    workbook["R02"].cell(row=7, column=7, value=5)       # nur Judge
    workbook.save(workbook_path)
    df = ex.load_results(directory)
    assert len(df) == 2
    r01 = df[df.blatt == "R01"].iloc[0]
    assert r01["human_bewertung"] == 2 and r01["judge_bewertung"] == 3
    r02 = df[df.blatt == "R02"].iloc[0]
    assert pd.isna(r02["human_bewertung"])
    assert r02["judge_bewertung"] == 5
    summaries = ex.summarize_results(df)
    assert int(summaries["paare"].iloc[0]["n"]) == 1  # nur beidseitig gefüllt
    assert pd.isna(summaries["paare"].iloc[0]["spearman"])  # n < 3: kein Rang-Koeffizient
    written = ex.export_results(directory, df, summaries)
    assert Path(written["results_long.csv"]).is_file()
    assert Path(written["summary_paare.csv"]).is_file()


def test_summary_of_empty_frame_is_empty():
    empty = pd.DataFrame(columns=["blatt", "stufe"])
    summaries = ex.summarize_results(empty)
    assert all(frame.empty for frame in summaries.values())


# --------------------------------------------------------------------------
# Spiegel-Formeln E7/F7 <- Übersicht M/N und Summary-Import (Fragebogen)
# --------------------------------------------------------------------------

def test_human_mirror_formulas_migrate_literals_and_are_idempotent(runs_root, template):
    info = init(template, levels=(0,))
    workbook_path = Path(info["directory"]) / "workbook.xlsx"
    workbook = openpyxl.load_workbook(workbook_path)
    workbook["R01"].cell(row=7, column=5, value=3)          # manuelle Bewertung (alt)
    workbook["R01"].cell(row=7, column=6, value="Regel 2")  # alter Grund
    workbook.save(workbook_path)

    result = ex.apply_human_mirror_formulas(workbook_path)
    assert result["ok"] and result["migrated_to_overview"] == 2
    assert result["formulas_set"] > 0
    workbook = openpyxl.load_workbook(workbook_path)
    overview = workbook["Übersicht"]
    assert workbook["R01"]["E7"].value == "=Übersicht!M2"
    assert workbook["R01"]["F7"].value == "=Übersicht!N2"
    assert overview.cell(row=2, column=13).value == 3
    assert overview.cell(row=2, column=14).value == "Regel 2"
    # Idempotent: zweiter Lauf ändert nichts
    second = ex.apply_human_mirror_formulas(workbook_path)
    assert second["migrated_to_overview"] == 0 and second["konflikte"] == 0


def test_human_mirror_conflicts_are_reported_not_overwritten(runs_root, template):
    info = init(template, levels=(0,))
    workbook_path = Path(info["directory"]) / "workbook.xlsx"
    workbook = openpyxl.load_workbook(workbook_path)
    overview = workbook["Übersicht"]
    overview.cell(row=2, column=13, value=5)  # Übersicht M2 bereits anders belegt
    workbook["R01"].cell(row=7, column=5, value=1)
    workbook.save(workbook_path)

    result = ex.apply_human_mirror_formulas(workbook_path)
    assert not result["ok"] and result["konflikte"] == 1
    assert "R01!E7" in result["konfliktzellen"]
    workbook = openpyxl.load_workbook(workbook_path)
    assert workbook["Übersicht"].cell(row=2, column=13).value == 5  # nicht überschrieben


def test_summary_import_transfers_human_ratings_and_load_results_resolves(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    workbook_path = directory / "workbook.xlsx"
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    ex.apply_human_mirror_formulas(workbook_path, make_backup=False)
    extract_overview_values(
        workbook_path, directory / "derived" / "workbook_summary.xlsx")

    # Mensch bewertet in der Summary (M/N):
    summary = openpyxl.load_workbook(directory / "derived" / "workbook_summary.xlsx")
    summary["Übersicht"].cell(row=2, column=13, value=2)
    summary["Übersicht"].cell(row=2, column=14, value="Konzept fehlt")
    summary.save(directory / "derived" / "workbook_summary.xlsx")

    result = ex.import_summary_ratings(directory)
    assert result["ok"] and result["uebernommen"] == 2
    workbook = openpyxl.load_workbook(workbook_path)
    assert workbook["Übersicht"].cell(row=2, column=13).value == 2
    # E7 bleibt Formel und spiegelt M/N:
    assert workbook["R01"]["E7"].value == "=Übersicht!M2"
    df = ex.load_results(directory)
    assert int(df[df.blatt == "R01"].iloc[0]["human_bewertung"]) == 2
    assert df[df.blatt == "R01"].iloc[0]["human_grund"] == "Konzept fehlt"
    # Idempotent: erneuter Import übernimmt nichts Neues
    second = ex.import_summary_ratings(directory)
    assert second["uebernommen"] == 0 and second["unveraendert"] == 2


def test_summary_import_reports_conflicts_and_missing_summary(runs_root, template):
    info = init(template, levels=(0,))
    directory = Path(info["directory"])
    with pytest.raises(ex.ExperimentError, match="Summary nicht gefunden"):
        ex.import_summary_ratings(directory)
    ex.apply_human_mirror_formulas(directory / "workbook.xlsx", make_backup=False)
    extract_overview_values(
        directory / "workbook.xlsx", directory / "derived" / "workbook_summary.xlsx")
    workbook = openpyxl.load_workbook(directory / "workbook.xlsx")
    workbook["Übersicht"].cell(row=2, column=13, value=5)  # abweichend zur späteren Summary
    workbook.save(directory / "workbook.xlsx")
    summary = openpyxl.load_workbook(directory / "derived" / "workbook_summary.xlsx")
    summary["Übersicht"].cell(row=2, column=13, value=1)
    summary.save(directory / "derived" / "workbook_summary.xlsx")

    result = ex.import_summary_ratings(directory)
    assert not result["ok"] and result["konflikte"] == 1
    assert "Übersicht!M2" in result["konfliktzellen"]
    # Bewusstes Überschreiben:
    forced = ex.import_summary_ratings(directory, overwrite=True)
    assert forced["ok"] and forced["konflikte"] == 0
    workbook = openpyxl.load_workbook(directory / "workbook.xlsx")
    assert workbook["Übersicht"].cell(row=2, column=13).value == 1


# --------------------------------------------------------------------------
# Regression: Smoke-Test (R02 fehlte im Abgleich)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("2026-12-09T14:00:23Z", "2026-12-09T14:00:23+00:00"),
    ("2026-12-09T14:00:23.4Z", "2026-12-09T14:00:23.400000+00:00"),
    ("2026-12-09T14:00:23.45+00:00", "2026-12-09T14:00:23.450000+00:00"),
    ("2026-12-09T14:00:23.4567Z", "2026-12-09T14:00:23.456700+00:00"),
    ("2026-12-09T14:00:23.456789123Z", "2026-12-09T14:00:23.456789+00:00"),
    ("2026-12-09T15:00:23.5+01:00", "2026-12-09T14:00:23.500000+00:00"),
    ("2026-12-09 14:00:23", "2026-12-09T14:00:23+00:00"),
])
def test_provider_timestamp_variants_parse_as_utc(raw, expected):
    # Python 3.10 kennt nur 3 oder 6 Bruchteilstellen; die API kürzt Nullen.
    assert ex._parse_provider_timestamp(raw).isoformat() == expected


def test_unparseable_timestamp_is_not_dropped(monkeypatch):
    payload = {"rows": [{"request_id": "r1", "attempts": [
        {"timestamp": "keine-zeit", "status": 200, "tokens": 682, "model": "m", "provider": "p", "cost": 0.0001},
        {"timestamp": "2026-12-09T14:00:23.4Z", "status": 200, "tokens": 668, "model": "m", "provider": "p", "cost": 0.0001},
    ]}], "has_more": False}

    class Response:
        status_code = 200

        def json(self):
            return payload

    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: Response())
    attempts = ex.fetch_provider_attempts("https://prov.test", "tok", "24h")
    assert len(attempts) == 2
    broken = next(a for a in attempts if a["usage_tok"] == 682)
    assert broken["_ts"] is None and broken["time_utc"] == "keine-zeit"
    readable = next(a for a in attempts if a["usage_tok"] == 668)
    assert readable["_ts"] == ex._parse_provider_timestamp("2026-12-09T14:00:23.4Z")
    rows = ex.match_provider_attempts(attempts, [])
    assert {row["model_abgleich"] for row in rows} == {"zeitstempel_unlesbar", "nicht_zugeordnet"}


def _smoke_records():
    """Zwei Tutor-Anfragen wie im Smoke-Test: Sendezeit, Empfangszeit (UTC)."""
    return [
        {"ts": datetime(2026, 12, 9, 14, 0, 19, 346000, tzinfo=timezone.utc),
         "sent": datetime(2026, 12, 9, 14, 0, 17, 900000, tzinfo=timezone.utc),
         "blatt": "R01", "stufe": "0", "model": "qwen3.8-27b", "antwort_sha256": "a"},
        {"ts": datetime(2026, 12, 9, 14, 0, 24, 397000, tzinfo=timezone.utc),
         "sent": datetime(2026, 12, 9, 14, 0, 19, 500000, tzinfo=timezone.utc),
         "blatt": "R02", "stufe": "0", "model": "qwen3.8-27b", "antwort_sha256": "b"},
    ]


def test_smoke_case_both_requests_match_with_fractional_timestamps():
    attempts = [
        {"status": 200, "usage_tok": 682, "model": "qwen3.8-27b", "provider": "entrim", "cost_eur": 0.000058,
         "_ts": ex._parse_provider_timestamp("2026-12-09T14:00:23.4Z"), "time_utc": "", "request_id": "x"},
        {"status": 200, "usage_tok": 668, "model": "qwen3.8-27b", "provider": "entrim", "cost_eur": 0.00009,
         "_ts": ex._parse_provider_timestamp("2026-12-09T14:00:18.514Z"), "time_utc": "", "request_id": "y"},
    ]
    rows = ex.match_provider_attempts(attempts, _smoke_records())
    matched = {row["usage_tok"]: row["matched_blatt"] for row in rows}
    assert matched == {682: "R02", 668: "R01"}
    assert all(row["model_abgleich"] == "ok" for row in rows)


def test_assignment_is_one_to_one_and_prefers_closest_pair():
    # Zwei Versuche liegen im Fenster beider Logzeilen; jede Logzeile darf nur einmal belegt werden.
    records = _smoke_records()
    attempts = [
        {"status": 200, "usage_tok": 1, "model": "", "provider": "p", "cost_eur": None, "_ts": records[1]["ts"]},
        {"status": 200, "usage_tok": 2, "model": "", "provider": "p", "cost_eur": None, "_ts": records[0]["ts"]},
    ]
    rows = ex.match_provider_attempts(attempts, records)
    by_tok = {row["usage_tok"]: row["matched_blatt"] for row in rows}
    assert by_tok == {1: "R02", 2: "R01"}
    assert len({row["matched_blatt"] for row in rows if row["matched_blatt"]}) == 2


def test_attempt_outside_interval_is_not_matched_even_if_close_to_sent_time():
    records = _smoke_records()
    late = {"status": 200, "usage_tok": 5, "model": "", "provider": "p", "cost_eur": None,
            "_ts": records[1]["ts"] + timedelta(seconds=5)}
    rows = ex.match_provider_attempts([late], records)
    assert rows[0]["model_abgleich"] == "nicht_zugeordnet"


def test_tutor_log_has_sent_time_before_received_time(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    with (directory / "tutor_log.csv").open(encoding="utf-8-sig") as handle:
        rows = [row for row in csv.DictReader(handle, delimiter=";") if row["outcome"] == "written"]
    assert rows and all(row["sent_utc"] and row["sent_utc"] <= row["timestamp_utc"] for row in rows)


def test_old_log_header_stays_authoritative_when_appending(tmp_path):
    # Altdatei ohne sent_utc: neue Zeilen bleiben in der Kopf-Reihenfolge (keine Spaltenverschiebung).
    path = tmp_path / "tutor_log.csv"
    path.write_text("timestamp_utc;blatt;hilfestufe;outcome\n", encoding="utf-8-sig")
    ex._append_csv(path, ex.TUTOR_LOG_COLUMNS, {"timestamp_utc": "T", "blatt": "R01",
                                                "hilfestufe": 0, "outcome": "written", "sent_utc": "S"})
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    assert lines[1] == "T;R01;0;written"
    with path.open(encoding="utf-8-sig") as handle:
        row = next(csv.DictReader(handle, delimiter=";"))
    assert row["outcome"] == "written" and row["blatt"] == "R01"


def test_two_tutor_requests_both_reach_the_workbook(runs_root, template, monkeypatch):
    """Smoke-Test-Regression: beide Anfragen müssen gemessen in Spalte D stehen.

    Die Logzeiten werden wie im Realbetrieb auf mehrere Sekunden Abstand gesetzt (der Fake
    antwortet sofort; Anfragen mit ms-Abstand wären nicht unterscheidbar)."""
    directory = Path(init(template, levels=(0,))["directory"])
    workbook_path = directory / "workbook.xlsx"
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get, sheets=["R01", "R02"])
    log = directory / "tutor_log.csv"
    with log.open(encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle, delimiter=";"))
    shift = {"R01": 0, "R02": 6}
    for row in rows:
        offset = timedelta(seconds=shift[row["blatt"]])
        row["timestamp_utc"] = (datetime.fromisoformat(row["timestamp_utc"]) + offset).isoformat(timespec="milliseconds")
        row["sent_utc"] = (datetime.fromisoformat(row["sent_utc"]) + offset).isoformat(timespec="milliseconds")
    with log.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    written = {row["blatt"]: row for row in rows if row["outcome"] == "written"}
    assert set(written) == {"R01", "R02"}

    def api_attempts(url, token, rng, timeout):
        attempts = []
        for sheet, tokens in (("R01", 668), ("R02", 682)):
            sent = datetime.fromisoformat(written[sheet]["sent_utc"])
            received = datetime.fromisoformat(written[sheet]["timestamp_utc"])
            stamp = (sent + (received - sent) / 2).astimezone(timezone.utc)
            text = stamp.strftime("%Y-%m-%dT%H:%M:%S") + "." + str(stamp.microsecond // 100000) + "Z"
            attempts.append({"status": 200, "usage_tok": tokens, "model": "tutor-alias", "provider": "p",
                             "cost_eur": 0.0001, "request_id": sheet, "time_utc": text,
                             "_ts": ex._parse_provider_timestamp(text)})
        return attempts

    result = ex.run_provider_transfer(directory, source="tutor", execute_live=True, fetch=api_attempts)
    assert result["zugeordnet"] == 2
    assert result["excel_status"] == {"in_excel_geschrieben": 2}
    assert str(sheet_cell(workbook_path, "R01", 7, 4)).startswith("668 (€")
    assert str(sheet_cell(workbook_path, "R02", 7, 4)).startswith("682 (€")


# --------------------------------------------------------------------------
# Verzögerte Provider-Daten: Warten bis zum Batch-Ende, offene Anfragen melden
# --------------------------------------------------------------------------

def _stale_attempt(seconds_before_now=3600):
    """Versuch einer früheren Anfrage (nicht zum aktuellen Batch gehörig)."""
    stamp = datetime.now(timezone.utc) - timedelta(seconds=seconds_before_now)
    return {"status": 200, "usage_tok": 99, "model": "tutor-alias", "provider": "p",
            "cost_eur": 0.0001, "request_id": "old", "time_utc": stamp.isoformat(), "_ts": stamp}


def test_provider_waits_until_batch_attempts_are_visible(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fake = FakeTutor()
    summary = run_round(directory, fake.post, get=fake.get, sheets=["R01", "R02"])
    calls = {"n": 0}

    def delayed_api(url, token, rng, timeout):
        calls["n"] += 1
        if calls["n"] == 1:  # erster Abruf: nur alte Versuche, wie im Smoke-Test
            return [_stale_attempt()]
        return [_attempt_at_log(directory, "R01", usage=668), _attempt_at_log(directory, "R02", usage=682)]

    sleeps = []
    result = ex.run_provider_transfer(
        directory, source="tutor", execute_live=True, since_utc=summary["batch_start_utc"],
        wait_seconds=600, poll_seconds=30, fetch=delayed_api, sleep=sleeps.append,
    )
    assert result["abfragen"] == 2
    assert sleeps == [30]
    assert result["zugeordnet"] == 2
    assert result["offen"] == []
    assert result["excel_status"] == {"in_excel_geschrieben": 2}
    assert str(sheet_cell(directory / "workbook.xlsx", "R02", 7, 4)).startswith("682 (€")


def test_provider_gives_up_after_wait_and_reports_open_items(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fake = FakeTutor()
    summary = run_round(directory, fake.post, get=fake.get, sheets=["R01", "R02"])
    workbook_path = directory / "workbook.xlsx"
    before = hashlib.sha256(workbook_path.read_bytes()).hexdigest()
    sleeps = []
    result = ex.run_provider_transfer(
        directory, source="tutor", execute_live=True, since_utc=summary["batch_start_utc"],
        wait_seconds=60, poll_seconds=30, fetch=lambda *a: [_stale_attempt()], sleep=sleeps.append,
    )
    assert result["abfragen"] == 3 and result["wartezeit_s"] == 60 and sleeps == [30, 30]
    assert result["zugeordnet"] == 0
    assert {item["blatt"] for item in result["offen"]} == {"R01", "R02"}
    assert all(abs(item["naechste_abweichung_s"]) > 3000 for item in result["offen"])
    assert hashlib.sha256(workbook_path.read_bytes()).hexdigest() == before  # keine Teilschreibung


def test_without_wait_the_api_is_queried_exactly_once(runs_root, template, monkeypatch):
    directory = Path(init(template, levels=(0,))["directory"])
    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    calls = []
    ex.run_provider_transfer(directory, source="tutor", execute_live=True,
                             fetch=lambda *a: calls.append(1) or [], sleep=lambda s: calls.append("sleep"))
    assert calls == [1]


def test_only_attempts_after_batch_start_count_as_pending(runs_root, template):
    old = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
    records = [{"ts": old, "sent": old, "blatt": "R09", "stufe": "0", "model": "", "antwort_sha256": ""}]
    since = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)
    assert ex._batch_pending([], records, since) == []
    assert len(ex._batch_pending([], records, None)) == 1


def test_open_item_reports_nearest_deviation():
    stamp = datetime(2026, 12, 9, 14, 0, 0, tzinfo=timezone.utc)
    records = [{"ts": stamp, "sent": stamp, "blatt": "R01", "stufe": "0", "model": "", "antwort_sha256": ""}]
    attempts = [{"status": 200, "usage_tok": 5, "model": "", "provider": "p", "cost_eur": None,
                 "_ts": stamp + timedelta(seconds=-125)}]
    items = ex.unmatched_records(attempts, records)
    assert items[0]["blatt"] == "R01"
    assert items[0]["naechste_abweichung_s"] == -125.0


# --------------------------------------------------------------------------
# Promptrevision (TUTOR_PROMT_REVISION): Mappe, Manifest, Drift
# --------------------------------------------------------------------------

def body_with_revision(revision, **kwargs):
    return 200, {**tutor_body(**kwargs), "prompt_revision": revision}, None


def health_with_revision(revision):
    def get(url, timeout):
        return 200, {**HEALTH, "prompt_revision": revision}, None
    return get


def test_prompt_revision_from_the_response_lands_in_a1_and_manifest(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor([body_with_revision("r1"), body_with_revision("r1")])
    summary = run_round(directory, fake.post, get=health_with_revision("r1"))

    assert summary["abbruch"] is None and summary["prompt_revision"] == "r1"
    workbook = openpyxl.load_workbook(directory / "workbook.xlsx")
    assert workbook["Übersicht"].cell(row=1, column=1).value == "r1"
    assert ex.read_prompt_revision(workbook) == "r1"
    assert ex.load_manifest(directory).observed.prompt_revision == "r1"
    assert set(ex.load_results(directory)["prompt_revision"]) == {"r1"}


def test_unknown_revision_stays_unknown(runs_root, template):
    """Ohne Serverangabe wird nichts geraten: A1 bleibt die Kopfzeile."""
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor()
    run_round(directory, fake.post, get=fake.get)
    workbook = openpyxl.load_workbook(directory / "workbook.xlsx")
    assert ex.read_prompt_revision(workbook) is None
    assert ex.load_manifest(directory).observed.prompt_revision is None
    assert ex.load_results(directory)["prompt_revision"].isna().all()


def test_changed_revision_in_a_response_aborts_the_round(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor([body_with_revision("r1"), body_with_revision("r2")])
    summary = run_round(directory, fake.post, get=health_with_revision("r1"))

    assert summary["abbruch"] == "prompt_revision_drift"
    assert summary["geschrieben"] == 1
    with (directory / ex.TUTOR_LOG).open(encoding="utf-8-sig", newline="") as handle:
        outcomes = [row["outcome"] for row in csv.DictReader(handle, delimiter=";")]
    assert outcomes[-1] == "prompt_revision_drift"
    workbook = openpyxl.load_workbook(directory / "workbook.xlsx")
    assert ex.read_prompt_revision(workbook) == "r1"


def test_health_revision_drift_blocks_before_sending(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    manifest = ex.load_manifest(directory)
    manifest.observed.prompt_revision = "r1"
    ex.write_manifest(directory, manifest)
    fake = FakeTutor()
    with pytest.raises(ex.ExperimentError, match="Promptrevisionsdrift"):
        run_round(directory, fake.post, get=health_with_revision("r2"))
    assert fake.calls == []


def test_set_prompt_revision_is_idempotent_and_rejects_a_second_revision(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    workbook = openpyxl.load_workbook(directory / "workbook.xlsx")
    assert ex.set_prompt_revision(workbook, "r1") is True
    assert ex.set_prompt_revision(workbook, "r1") is False
    assert ex.set_prompt_revision(workbook, None) is False
    with pytest.raises(ex.ExperimentError, match="Promptrevision der Mappe"):
        ex.set_prompt_revision(workbook, "r2")


def test_summary_inherits_the_revision_cell(runs_root, template, tmp_path):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor([body_with_revision("r1"), body_with_revision("r1")])
    run_round(directory, fake.post, get=health_with_revision("r1"))
    result = extract_overview_values(directory / "workbook.xlsx", tmp_path / "summary.xlsx")
    assert result["prompt_revision"] == "r1"
    summary = openpyxl.load_workbook(tmp_path / "summary.xlsx")
    assert summary["Übersicht"].cell(row=1, column=1).value == "r1"


# --------------------------------------------------------------------------
# Markdown-Berichte
# --------------------------------------------------------------------------

def test_markdown_report_contains_results_and_no_code(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    fake = FakeTutor([body_with_revision("r1"), body_with_revision("r1")])
    run_round(directory, fake.post, get=health_with_revision("r1"))
    df = ex.load_results(directory)
    summaries = ex.summarize_results(df)

    path = ex.write_markdown_report(
        directory, df, summaries,
        tables={"Token und Kosten": pd.DataFrame([{"tokens": 10, "kosten_eur": None}])},
    )
    text = path.read_text(encoding="utf-8")
    assert path == directory / "derived" / "auswertung.md"
    assert "Promptrevision (`TUTOR_PROMT_REVISION`): **r1**" in text
    assert "## 2. Ergebnisse je Stufe" in text
    assert "## 6. Token und Kosten" in text
    assert "| tokens | kosten_eur |" in text and "| 10 | – |" in text  # fehlend bleibt fehlend
    assert "```" not in text and "import " not in text
    assert "Grenzen" in text


def test_markdown_table_renders_missing_values_and_escapes_pipes():
    frame = pd.DataFrame([{"a": None, "b": "x|y", "c": 1.5}])
    table = ex.markdown_table(frame)
    assert "| – | x\\|y | 1.5 |" in table
    assert ex.markdown_table(pd.DataFrame()) == "_keine Daten_"


def test_overall_report_groups_experiments_by_prompt_revision(runs_root, template):
    first = Path(init(template, experiment_id="exp-r1", levels=(0,))["directory"])
    run_round(first, FakeTutor([body_with_revision("r1"), body_with_revision("r1")]).post,
              get=health_with_revision("r1"))
    second = Path(init(template, experiment_id="exp-r2", levels=(0,))["directory"])
    run_round(second, FakeTutor([body_with_revision("r2"), body_with_revision("r2")]).post,
              get=health_with_revision("r2"))
    third = Path(init(template, experiment_id="exp-alt", levels=(0,))["directory"])
    run_round(third, FakeTutor().post, get=FakeTutor().get)

    path = ex.write_overall_report()
    text = path.read_text(encoding="utf-8")
    assert path == ex.experiments_root() / "Gesamtauswertung.md"
    assert "## 1. Überblick je Promptrevision" in text
    assert "## 2. Promptrevision `r1`" in text
    assert "## 3. Promptrevision `r2`" in text
    assert "## 4. Promptrevision `unbekannt`" in text  # nie geraten
    assert "exp-alt" in text and "exp-r1" in text and "exp-r2" in text


def test_overall_report_reports_unreadable_experiments(runs_root, template):
    directory = Path(init(template, experiment_id="exp-ok", levels=(0,))["directory"])
    run_round(directory, FakeTutor([body_with_revision("r1"), body_with_revision("r1")]).post,
              get=health_with_revision("r1"))
    broken = ex.experiments_root() / "exp-kaputt"
    broken.mkdir(parents=True)
    (broken / "experiment.json").write_text("{", encoding="utf-8")

    overviews, problems = ex.collect_experiment_overviews()
    assert [entry["experiment_id"] for entry in overviews] == ["exp-ok"]
    assert problems and problems[0].startswith("exp-kaputt")
    assert "Nicht lesbare Experimente" in ex.write_overall_report().read_text(encoding="utf-8")


def test_judge_round_records_the_observed_prompt_revision(runs_root, template):
    """Der Judge-Lauf übernimmt die beobachtete Revision in Manifest und Ergebnis."""
    directory = Path(init(template, levels=(0,))["directory"])
    _prefill_hints(directory / "workbook.xlsx", {("R01", 7): "Hinweis eins"})
    result = ex.run_judge_round(
        directory, base_url="http://judge.test", execute_live=True,
        judge_model="judge-alias",
        transport=judge_transport([], config_revision="r1", response_revision="r1"),
    )
    assert result["prompt_revision"] == "r1"
    assert ex.load_manifest(directory).observed.prompt_revision == "r1"


def test_judge_round_aborts_on_prompt_revision_drift(runs_root, template):
    directory = Path(init(template, levels=(0,))["directory"])
    manifest = ex.load_manifest(directory)
    manifest.observed.prompt_revision = "r1"
    ex.write_manifest(directory, manifest)
    _prefill_hints(directory / "workbook.xlsx", {("R01", 7): "Hinweis eins"})
    with pytest.raises(Exception, match="Promptrevisionsdrift"):
        ex.run_judge_round(
            directory, base_url="http://judge.test", execute_live=True,
            judge_model="judge-alias",
            transport=judge_transport([], config_revision="r2", response_revision="r2"),
        )
    # nichts geschrieben
    assert ex.load_results(directory)["judge_bewertung"].isna().all()
