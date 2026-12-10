"""Offline-Tests für evaluation/notebooks/auswertung.ipynb.

Die Code-Zellen werden in-process ausgeführt (vertrauenswürdiger Repo-Code);
matplotlib im Agg-Backend, kein Netz. Ein synthetisches Experiment im
Temp-Ordner dient als Datenbasis; optionale Schreiber (Summary-Transfer,
Export) werden über die Notebook-Variablen gesteuert.
"""

import hashlib
import json
from pathlib import Path

import matplotlib
import nbformat
import openpyxl
import pytest
import requests

matplotlib.use("Agg")

from evaluation import judge_experiment as ex
from evaluation.extract_summary import extract_overview_values

NOTEBOOK = Path(__file__).resolve().parents[1] / "evaluation" / "notebooks" / "auswertung.ipynb"
CONFIG_MARK = "EXPERIMENT_ID = "

REPO_CODE = Path(__file__).resolve().parents[1]
TASK = REPO_CODE / "tasks" / "ableitung_kettenregel_cos_002.json"
HYPOTHESES = REPO_CODE.parent / "docs" / "eval" / "kettenregel_klausur2_wise25_26" / "hypothesen.json"
QUESTION = "Gegeben ist die Funktion f(x)=cos(x^2+1). Bestimmen Sie f'(x)."


def _synthetic_template(path: Path) -> Path:
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    overview = workbook.create_sheet("Übersicht")
    for col, title in enumerate(
        ["#", "Blatt", "Studierendenantwort", "STACK-Status", "Punkte",
         "Fehlerklasse (Hypothese)", "Kontrolle", "Erwartung an Tutor (Stufe 0)", "Notiz",
         "Tutor LLM", "Tutor LLM Systempromt", "Tutor LLM Antwort (Stufe 0)",
         "Menschliche Bewertung (0-5)", "Menschliche Bewertung Grund",
         "Judge LLM Systempromt", "Judge LLM", "Judge LLM Bewertung (Stufe 0)",
         "Judge LLM Begründung (Stufe 0)"], start=1):
        overview.cell(row=1, column=col, value=title)
    answers = {"R01": "-2*x*sin(x^2+1)", "R02": "-sin(x^2+1)*2*x"}
    statuses = {"R01": "Falsch", "R02": "Falsch"}
    for index, (name, answer) in enumerate(answers.items(), start=2):
        overview.cell(row=index, column=2, value=name)
        overview.cell(row=index, column=3, value=answer)
        overview.cell(row=index, column=4, value=statuses[name])
    standard = json.dumps(ex.STANDARD_CONTEXT, indent=2, ensure_ascii=False)
    for name, answer in answers.items():
        ws = workbook.create_sheet(name)
        ws.cell(row=2, column=1, value=QUESTION)
        ws.cell(row=2, column=2, value=answer)
        ws.cell(row=2, column=3, value=standard)
        ws.cell(row=6, column=1, value="Hilfestufe")
        ws.cell(row=6, column=3, value="LLM Tutor Antwort")
        ws.cell(row=6, column=4, value="Token (geschätzt)")
        ws.cell(row=6, column=5, value="Bewertung (0-5)")
        ws.cell(row=6, column=6, value="Grund")
        ws.cell(row=6, column=7, value="Judge LLM Bewertung")
        ws.cell(row=6, column=8, value="Judge LLM Begründung")
        for offset, level in enumerate(range(5)):
            ws.cell(row=7 + offset, column=1, value=level)
        # Spiegelformeln wie in der (migrierten) Vorlage: E7/F7 <- Übersicht M/N
        overview_row = 2 + list(answers).index(name)
        ws["E7"] = f"=Übersicht!M{overview_row}"
        ws["F7"] = f"=Übersicht!N{overview_row}"
    workbook.save(path)
    return path


def _build_experiment(runs_root: Path, experiment_id: str = "aus-test-001") -> Path:
    runs_root.mkdir(parents=True, exist_ok=True)
    template = _synthetic_template(runs_root / "vorlage.xlsx")
    info = ex.init_experiment(
        experiment_id, template_path=template, task_path=TASK, hypotheses_path=HYPOTHESES,
        tutor_model="tutor-alias", levels=(0,), sheets=(),
    )
    directory = Path(info["directory"])
    workbook_path = directory / "workbook.xlsx"
    workbook = openpyxl.load_workbook(workbook_path)
    workbook["R01"]["C7"] = "Welche Regel hast du bisher angewendet?"
    workbook["R01"]["E2"] = "tutor-alias"
    workbook["R01"]["F2"] = "judge-alias"
    workbook["R01"]["G7"] = 3
    workbook["R01"]["H7"] = "Begründung Judge"
    workbook["R02"]["C7"] = "Die Kettenregel hilft hier."
    workbook["R02"]["E2"] = "tutor-alias"
    workbook["R02"]["F2"] = "judge-alias"
    workbook["R02"]["G7"] = 5
    workbook["R02"]["H7"] = "Begründung Judge"
    workbook.save(workbook_path)
    extract_overview_values(workbook_path, directory / "derived" / "workbook_summary.xlsx")
    summary = openpyxl.load_workbook(directory / "derived" / "workbook_summary.xlsx")
    summary["Übersicht"].cell(row=2, column=13, value=3)   # R01 human
    summary["Übersicht"].cell(row=2, column=14, value="passt")
    summary["Übersicht"].cell(row=3, column=13, value=4)   # R02 human
    summary["Übersicht"].cell(row=3, column=14, value="gut")
    summary.save(directory / "derived" / "workbook_summary.xlsx")
    return directory


class _Resp:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def _load():
    return nbformat.read(NOTEBOOK, as_version=4)


def _code_cells(nb):
    return [(index, "".join(cell["source"])) for index, cell in enumerate(nb.cells) if cell.cell_type == "code"]


DEMO_DEFAULTS = {
    "EXPERIMENT_ID": "'aus-test-001'",
    "TRANSFER_SUMMARY_RATINGS": "False",
    "SAVE_PLOTS": "False",
}


def _set_config_lines(source: str, values: dict) -> str:
    import re

    for name, literal in values.items():
        source, count = re.subn(r"^" + name + r" = .*$", name + " = " + literal, source, count=1, flags=re.M)
        assert count == 1, "Konfigurationszeile fehlt: " + name
    return source


class _Runner:
    """Führt Zellen in einem gemeinsamen Namensraum aus (wie Run All)."""

    def __init__(self, overrides=None):
        self.nb = _load()
        self.namespace = {"__name__": "__auswertung_notebook_test__"}
        self.overrides = dict(DEMO_DEFAULTS)
        for _old, new in (overrides or {}).items():
            name, _sep, literal = new.partition(" = ")
            self.overrides[name] = literal
        self.sources = dict(_code_cells(self.nb))
        self._config_done = False

    def _source(self, index):
        source = self.sources[index]
        if CONFIG_MARK in source:
            source = _set_config_lines(source, self.overrides)
            self._config_done = True
        elif self._config_done:
            # Nach der Konfigurationszelle gelten Namespace-Overrides (z. B. EXPERIMENT_ID).
            source = source
        return source

    def run_all(self):
        for index in self.sources:
            self.run(index)

    def run(self, index):
        exec(compile(self._source(index), "auswertung.ipynb[" + str(index) + "]", "exec"), self.namespace)

    def set_after_config(self, **values):
        """Überschreibt Namespace-Werte nach der Konfigurationszelle."""
        self.namespace.update(values)


# --------------------------------------------------------------------------
# Committeter Zustand
# --------------------------------------------------------------------------

def _committed_notebook_bytes() -> bytes:
    """Committeter Notebook-Stand (git show HEAD:), nicht die Arbeitskopie (E-A3)."""
    import subprocess

    repo_root = NOTEBOOK.parents[2]
    relative = NOTEBOOK.relative_to(repo_root.parent)
    result = subprocess.run(
        ["git", "-C", str(repo_root), "show", "HEAD:" + relative.as_posix()],
        capture_output=True,
    )
    if result.returncode == 0 and result.stdout:
        return result.stdout
    return NOTEBOOK.read_bytes()


def test_committed_notebook_is_output_free_and_offline_by_default():
    raw = json.loads(_committed_notebook_bytes().decode("utf-8"))
    for cell in raw["cells"]:
        if cell["cell_type"] == "code":
            assert cell["outputs"] == []
            assert cell["execution_count"] is None
    nb = nbformat.reads(_committed_notebook_bytes().decode("utf-8"), as_version=4)
    nbformat.validate(nb)
    config_source = next(source for _index, source in _code_cells(nb) if CONFIG_MARK in source)
    for line in ["TRANSFER_SUMMARY_RATINGS = False", "SAVE_PLOTS = False",
                 "IMPORT_OVERWRITE_HUMAN_RATINGS = False"]:
        assert line in config_source, line


# --------------------------------------------------------------------------
# Fehlendes Experiment: klare Meldung, keine Schreibzugriffe
# --------------------------------------------------------------------------

def test_missing_experiment_fails_cleanly_without_writes(monkeypatch, tmp_path):
    def forbid_network(*args, **kwargs):
        pytest.fail("Auswertung darf kein Netz nutzen")

    monkeypatch.setattr(requests, "get", forbid_network)
    monkeypatch.setattr(requests, "post", forbid_network)
    monkeypatch.setenv("TUTOR_EVALUATION_RUNS", str(tmp_path / "runs"))
    runner = _Runner({"EXPERIMENT_ID = 'aus-test-001'": "EXPERIMENT_ID = 'fehlt-001'"})
    with pytest.raises(SystemExit, match="nicht gefunden"):
        runner.run_all()
    assert not (tmp_path / "runs" / "manual" / "fehlt-001").exists()


# --------------------------------------------------------------------------
# Vollständiger Offline-Durchlauf mit synthetischem Experiment
# --------------------------------------------------------------------------

@pytest.fixture
def experiment_env(monkeypatch, tmp_path):
    runs = tmp_path / "runs"
    monkeypatch.setenv("TUTOR_EVALUATION_RUNS", str(runs))
    directory = _build_experiment(runs)
    monkeypatch.chdir(NOTEBOOK.parent)

    import matplotlib.pyplot as plt
    monkeypatch.setattr(plt, "show", lambda: plt.close("all"))
    return {"runs": runs, "directory": directory}


def test_full_offline_roundtrip_with_transfer_export_and_plots(monkeypatch, experiment_env):
    def forbid_network(*args, **kwargs):
        pytest.fail("Auswertung darf kein Netz nutzen")

    monkeypatch.setattr(requests, "get", forbid_network)
    monkeypatch.setattr(requests, "post", forbid_network)
    derived = experiment_env["directory"] / "derived"

    before_workbook = hashlib.sha256((experiment_env["directory"] / "workbook.xlsx").read_bytes()).hexdigest()
    runner = _Runner({"TRANSFER_SUMMARY_RATINGS = False": "TRANSFER_SUMMARY_RATINGS = True"})
    runner.run_all()

    # Transfer: 4 Zellen (2 Zeilen × Bewertung/Grund) aus der Summary übernommen
    workbook = openpyxl.load_workbook(experiment_env["directory"] / "workbook.xlsx")
    assert workbook["Übersicht"].cell(row=2, column=13).value == 3
    assert workbook["Übersicht"].cell(row=3, column=14).value == "gut"
    assert workbook["R01"]["E7"].value == "=Übersicht!M2"
    assert hashlib.sha256((experiment_env["directory"] / "workbook.xlsx").read_bytes()).hexdigest() != before_workbook

    # Kennzahlen: ein Judge, ein Paar je Blatt, exakte Übereinstimmung 1/2
    agreement = runner.namespace["agreement_df"]
    assert list(agreement["judge_modell"]) == ["judge-alias"]
    row = agreement.iloc[0]
    assert int(row["n_paare"]) == 2
    assert float(row["exakte_uebereinstimmung"]) == 0.5
    assert float(row["mittlere_abs_abweichung"]) == 0.5

    # Daten: ein Tutor-Modell, zwei Judge-Werte
    results = runner.namespace["results_df"]
    assert sorted(results["tutor_modell"].dropna().unique()) == ["tutor-alias"]
    assert int(results["human_bewertung"].notna().sum()) == 2

    # Ergebnisse (aus experiment.ipynb übernommen): Zusammenfassungen und Export
    summaries = runner.namespace["summaries"]
    assert int(summaries["paare"].iloc[0]["n"]) == 2
    written = runner.namespace["written"]
    assert Path(written["results_long.csv"]).is_file()
    for name in ("summary_je_stufe.csv", "summary_je_stufe_status.csv", "summary_paare.csv", "summary_heatmap.csv"):
        assert (derived / name).is_file()

    # Export + Plots-Dateien (SAVE_PLOTS aus → keine PNGs; CSVs geschrieben)
    assert (derived / "auswertung_uebereinstimmung.csv").is_file()
    assert (derived / "auswertung_verteilung.csv").is_file()
    assert (derived / "auswertung_status.csv").is_file()
    assert not list(derived.glob("auswertung_plot_*.png"))

    # CSV ist semikolonsepariert mit BOM (wie export_results)
    content = (derived / "auswertung_uebereinstimmung.csv").read_text(encoding="utf-8-sig")
    assert ";" in content and "judge_modell" in content

    # Markdown: vollstaendige Auswertung je Experiment und Gesamtbericht je Revision
    report = (derived / "auswertung.md").read_text(encoding="utf-8")
    assert "# Auswertung: aus-test-001" in report
    assert "Promptrevision (`TUTOR_PROMT_REVISION`): **unbekannt**" in report  # nie geraten
    assert "## 2. Ergebnisse je Stufe" in report and "judge-alias" in report
    assert "```" not in report
    overall = (experiment_env["runs"] / "manual" / "Gesamtauswertung.md").read_text(encoding="utf-8")
    assert "## 1. Überblick je Promptrevision" in overall
    assert "Promptrevision `unbekannt`" in overall and "aus-test-001" in overall


def test_plot_export_writes_pngs(monkeypatch, experiment_env):
    monkeypatch.setattr(requests, "get", lambda *a, **k: pytest.fail("kein Netz"))
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("kein Netz"))
    derived = experiment_env["directory"] / "derived"

    runner = _Runner({"SAVE_PLOTS = False": "SAVE_PLOTS = True"})
    runner.run_all()
    pngs = sorted(derived.glob("auswertung_plot_*.png"))
    assert len(pngs) == 3


def test_transfer_off_by_default_touches_nothing(monkeypatch, experiment_env):
    monkeypatch.setattr(requests, "get", lambda *a, **k: pytest.fail("kein Netz"))
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("kein Netz"))
    workbook_path = experiment_env["directory"] / "workbook.xlsx"
    before = hashlib.sha256(workbook_path.read_bytes()).hexdigest()

    runner = _Runner()
    runner.run_all()
    assert hashlib.sha256(workbook_path.read_bytes()).hexdigest() == before
