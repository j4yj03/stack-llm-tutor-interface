"""Offline-Tests für evaluation/notebooks/experiment.ipynb.

Die Code-Zellen werden in-process ausgeführt (vertrauenswürdiger Repo-Code). Netz
(requests) ist gemockt, Vorlage und Runs-Ordner zeigen auf Temp-Pfade, Credentials
sind Dummywerte. Der Notebook-Ordner ist das Arbeitsverzeichnis, wie bei Run All.
"""

import hashlib
import json
import re
from pathlib import Path

import nbformat
import openpyxl
import pytest
import requests

from evaluation import judge_experiment as ex
from app.schemas import MANUAL_SCALE_RULE_ID

NOTEBOOK = Path(__file__).resolve().parents[1] / "evaluation" / "notebooks" / "experiment.ipynb"
CONFIG_MARK = "EXPERIMENT_ID = "

QUESTION = "Gegeben ist die Funktion f(x)=cos(x^2+1). Bestimmen Sie f'(x)."


def _synthetic_template(path: Path) -> Path:
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    overview = workbook.create_sheet("Übersicht")
    for col, title in enumerate(["", "Blatt", "Antwort", "Status", "Punkte"], start=1):
        overview.cell(row=1, column=col, value=title or None)
    for col, title in enumerate(
        ["Tutor LLM", "Tutor LLM Systempromt", "Tutor LLM Antwort (Stufe 0)",
         "Menschliche Bewertung (0-5)", "Menschliche Bewertung Grund",
         "Judge LLM Systempromt", "Judge LLM", "Judge LLM Bewertung (Stufe 0)",
         "Judge LLM Begründung (Stufe 0)"], start=10,
    ):
        overview.cell(row=1, column=col, value=title)
    answers = {"R01": "-2*x*sin(x^2+1)", "R02": "-sin(x^2+1)*2*x"}
    statuses = {"R01": "Richtig", "R02": "Falsch"}
    for index, name in enumerate(answers, start=2):
        overview.cell(row=index, column=2, value=name)
        overview.cell(row=index, column=3, value=answers[name])
        overview.cell(row=index, column=4, value=statuses[name])
        overview.cell(row=index, column=10,
                      value='=INDIRECT("\'" & B%d & "\'!E2")' % index)
        overview.cell(row=index, column=12,
                      value='=INDIRECT("\'" & B%d & "\'!C7")' % index)
        overview.cell(row=index, column=16,
                      value='=INDIRECT("\'" & B%d & "\'!F2")' % index)
        overview.cell(row=index, column=17,
                      value='=INDIRECT("\'" & B%d & "\'!G7")' % index)
    # AVG-Zeilen wie in der Vorlage: Labels in M/Q, Summenformeln darunter (keine Bewertungen).
    overview.cell(row=36, column=13, value="AVG")
    overview.cell(row=36, column=17, value="Judge LLM AVG")
    overview.cell(row=37, column=13, value="=AVERAGE(M2:M34)")
    overview.cell(row=37, column=17, value="=AVERAGE(Q2:Q34)")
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
        for offset, level in enumerate(range(5)):
            ws.cell(row=7 + offset, column=1, value=level)
    workbook.save(path)
    return path


class _Resp:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


HEALTH = {"status": "ok", "config_sha256": "abc", "default_model": "tutor-alias",
          "hint_policy": {"0": {"name": "Diagnose"}}}
JUDGE_CONFIG = {
    "config_sha256": "abc",
    "manual_judge_rule_id": MANUAL_SCALE_RULE_ID,
    "judge_model": "judge-alias",
    "judge_parameters": {"max_tokens": 3000},
    "configuration": {
        "hint_policy": {str(level): {"name": "n", "goal": "g", "max_words": 60} for level in range(5)},
        "generation": {"model": "tutor-alias"},
        "tutor_rules": {"diagnosis_mode": "provided", "ask_activating_question": True,
                        "hide_hint_level": True, "enforce_word_limit": True},
    },
}


class _Network:
    """Zählt und beantwortet alle requests-Aufrufe; unbekannte URLs scheitern laut."""

    def __init__(self):
        self.calls = []

    def get(self, url, *args, **kwargs):
        self.calls.append(("GET", url))
        if url.endswith("/health"):
            return _Resp(200, HEALTH)
        if url.endswith("/api/evaluation/config"):
            return _Resp(200, JUDGE_CONFIG)
        raise AssertionError("unerwartete GET-URL: " + url)

    def post(self, url, *args, **kwargs):
        self.calls.append(("POST", url))
        payload = kwargs.get("json") or {}
        if url.endswith("/api/tutor/start"):
            return _Resp(200, {
                "hint": "Welche Ableitungsregel nutzt du?",
                "model": "tutor-alias",
                "chat_id": "00000000-0000-4000-8000-000000000002",
                "config_sha256": "abc",
                "prompt_messages": [{"role": "system", "content": "AKTUELLE HILFESTUFE:\n0 - D\n\nALLGEMEINE REGELN:\n- R"},
                                    {"role": "user", "content": "x"}],
                "configuration": {"tutor_rules": {"extra_rules": {}}},
            })
        if url.endswith("/api/evaluation/judge"):
            return _Resp(200, {
                "manual_judgement": {"bewertung": 4, "begruendung": "ok"},
                "judge_model": payload.get("judge_model") or "judge-alias",
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_SCALE_RULE_ID,
                "prompt_messages": [{"role": "system", "content": "JUDGE"}, {"role": "user", "content": "U"}],
            })
        raise AssertionError("unerwartete POST-URL: " + url)


@pytest.fixture
def notebook_env(monkeypatch, tmp_path):
    runs = tmp_path / "runs"
    template = _synthetic_template(tmp_path / "vorlage.xlsx")
    monkeypatch.setenv("TUTOR_EVALUATION_RUNS", str(runs))
    # Dummy-Credentials: verhindern, dass die Bootstrap-Zelle echte Werte aus code/.env lädt.
    for name in ("EVALUATION_LLM_API_KEY", "TUTOR_LLM_API_KEY",
                 "PROVIDER_MANAGEMENT_API_URL", "PROVIDER_MANAGEMENT_API_TOKEN"):
        monkeypatch.setenv(name, "test-dummy")
    monkeypatch.setattr(ex, "DEFAULT_TEMPLATE", template)
    monkeypatch.chdir(NOTEBOOK.parent)
    return {"runs": runs, "template": template, "tmp": tmp_path}


def _load():
    return nbformat.read(NOTEBOOK, as_version=4)


def _code_cells(nb):
    return [(index, "".join(cell["source"])) for index, cell in enumerate(nb.cells) if cell.cell_type == "code"]


DEMO_DEFAULTS = {
    "EXPERIMENT_ID": "'exp-demo-001'",
    "DESCRIPTION": "''",
    "MODE": "'demo'",
    "EXECUTE_LIVE": "False",
    "CONFIRM_ISOLATED_TUTOR": "False",
    "NORMALIZE_TEMPLATE_WRITE": "False",
    "REPAIR_WORKBOOK_WRITE": "False",
    "TRANSFER_PROVIDER_USAGE_TUTOR": "False",
    "TRANSFER_PROVIDER_USAGE_JUDGE": "False",
    "LIMIT": "None",
}


def _set_config_lines(source: str, values: dict) -> str:
    """Setzt Konfigurationszeilen `NAME = …` gezielt; unabhängig vom Arbeitsstand des Nutzers."""
    for name, literal in values.items():
        source, count = re.subn(r"^" + name + r" = .*$", name + " = " + literal, source, count=1, flags=re.M)
        assert count == 1, "Konfigurationszeile fehlt: " + name
    return source


class _Runner:
    """Führt Zellen in einem gemeinsamen Namensraum aus (wie Run All).

    Die Konfigurationszeilen werden immer auf Demo-Standard gesetzt; `replacements`
    überschreibt gezielt einzelne Werte (Schlüssel = alter Text, Wert = neuer Text
    der Form `NAME = literal`). So hängen die Tests nicht vom Arbeitsstand des
    Notebooks ab (der Nutzer führt dort seine Live-Läufe durch).
    """

    def __init__(self, replacements=None):
        self.nb = _load()
        self.namespace = {"__name__": "__experiment_notebook_test__"}
        self.overrides = dict(DEMO_DEFAULTS)
        for _old, new in (replacements or {}).items():
            name, _sep, literal = new.partition(" = ")
            self.overrides[name] = literal
        self.sources = dict(_code_cells(self.nb))

    def _source(self, index):
        source = self.sources[index]
        if CONFIG_MARK in source:
            source = _set_config_lines(source, self.overrides)
        return source

    def run_all(self):
        for index in self.sources:
            self.run(index)

    def run(self, index):
        exec(compile(self._source(index), "experiment.ipynb[" + str(index) + "]", "exec"), self.namespace)

    def find(self, marker):
        for index, source in self.sources.items():
            if marker in source:
                return index
        raise AssertionError("Zelle nicht gefunden: " + marker)


# --------------------------------------------------------------------------
# Committierter Zustand
# --------------------------------------------------------------------------

def _committed_notebook_bytes() -> bytes:
    """Committeter Notebook-Stand (git show HEAD:), nicht die Arbeitskopie.

    Der Nutzer führt Live-Läufe in der Arbeitskopie durch; der Commit-Test
    prüft deshalb den Repository-Stand (E-A3, Beobachtung N-07). Ohne git
    (z. B. Archiv ohne .git) dient die Arbeitsdatei als Fallback.
    """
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


def test_committed_notebook_is_output_free_and_demo_by_default():
    raw = json.loads(_committed_notebook_bytes().decode("utf-8"))
    for cell in raw["cells"]:
        if cell["cell_type"] == "code":
            assert cell["outputs"] == []
            assert cell["execution_count"] is None
    nb = nbformat.reads(_committed_notebook_bytes().decode("utf-8"), as_version=4)
    nbformat.validate(nb)
    config_source = next(source for _index, source in _code_cells(nb) if CONFIG_MARK in source)
    for line in ["MODE = 'demo'", "EXECUTE_LIVE = False", "CONFIRM_ISOLATED_TUTOR = False",
                 "NORMALIZE_TEMPLATE_WRITE = False", "TRANSFER_PROVIDER_USAGE_TUTOR = False",
                 "TRANSFER_PROVIDER_USAGE_JUDGE = False"]:
        assert line in config_source, line


# --------------------------------------------------------------------------
# Demo: offline, keine Dateien
# --------------------------------------------------------------------------

def test_demo_run_is_offline_and_writes_nothing(monkeypatch, notebook_env):
    def forbidden(*args, **kwargs):
        raise AssertionError("Demo darf kein Netz nutzen")

    monkeypatch.setattr(requests, "get", forbidden)
    monkeypatch.setattr(requests, "post", forbidden)
    before = hashlib.sha256(notebook_env["template"].read_bytes()).hexdigest()
    runner = _Runner()
    runner.run_all()
    assert not notebook_env["runs"].exists() or not any(notebook_env["runs"].rglob("*"))
    assert hashlib.sha256(notebook_env["template"].read_bytes()).hexdigest() == before
    assert runner.namespace["MODE"] == "demo"
    assert runner.namespace["IS_LIVE"] is False


def test_demo_tutor_preview_is_available_without_network(monkeypatch, notebook_env):
    monkeypatch.setattr(requests, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("kein Netz")))
    runner = _Runner()
    runner.run_all()
    runner.namespace["_on_preview"](None)
    runner.namespace["_on_send_all"](None)  # im Demo-Modus ohne Wirkung
    assert not notebook_env["runs"].exists() or not any(notebook_env["runs"].rglob("*"))


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------

def test_live_without_execute_flag_is_refused(notebook_env):
    runner = _Runner({"MODE = 'demo'": "MODE = 'live'"})
    with pytest.raises(ValueError, match="EXECUTE_LIVE"):
        runner.run_all()


def test_template_write_requires_live_gate(notebook_env):
    runner = _Runner({"NORMALIZE_TEMPLATE_WRITE = False": "NORMALIZE_TEMPLATE_WRITE = True"})
    with pytest.raises(ValueError, match="NORMALIZE_TEMPLATE_WRITE"):
        runner.run_all()


def test_repair_write_requires_live_gate(notebook_env):
    runner = _Runner({"REPAIR_WORKBOOK_WRITE = False": "REPAIR_WORKBOOK_WRITE = True"})
    with pytest.raises(ValueError, match="REPAIR_WORKBOOK_WRITE"):
        runner.run_all()


# --------------------------------------------------------------------------
# Live mit gemocktem Netz über die Notebook-Zellen
# --------------------------------------------------------------------------

def test_mocked_live_roundtrip_through_notebook_cells(monkeypatch, notebook_env):
    network = _Network()
    monkeypatch.setattr(requests, "get", network.get)
    monkeypatch.setattr(requests, "post", network.post)
    template_before = hashlib.sha256(notebook_env["template"].read_bytes()).hexdigest()

    runner = _Runner({
        "MODE = 'demo'": "MODE = 'live'",
        "EXECUTE_LIVE = False": "EXECUTE_LIVE = True",
        "CONFIRM_ISOLATED_TUTOR = False": "CONFIRM_ISOLATED_TUTOR = True",
    })
    runner.run_all()
    assert runner.namespace["IS_LIVE"] is True

    # Phase 1: Tutor-Antworten über den Button-Handler (nicht Run All).
    experiment = notebook_env["runs"] / "manual" / "exp-demo-001"
    summary_path = experiment / "derived" / "workbook_summary.xlsx"
    blank_summary = openpyxl.load_workbook(summary_path, data_only=True)
    assert blank_summary["Übersicht"]["L2"].value in (None, "")  # noch keine Tutor-Antwort
    runner.namespace["_on_send_all"](None)
    # Phase 2: Judge über den Button-Handler.
    runner.namespace["_on_judge_run"](None)
    # Fragebogen-Summary nach den Batches erneut ausführen: Mappe ist neuer,
    # Summary noch unbewertet -> sie wird neu erzeugt (AVG-Zeilen sind keine Bewertungen).
    runner.run(runner.find("extract_overview_values"))
    assert summary_path.is_file()
    regenerated = openpyxl.load_workbook(summary_path, data_only=True)
    reg = regenerated["Übersicht"]
    assert reg["J2"].value == "tutor-alias"  # Tutor-Alias aus der Mappe aufgelöst
    assert reg["L2"].value == "Welche Ableitungsregel nutzt du?"  # Tutor-Antwort (Stufe 0)
    assert reg["P2"].value == "judge-alias"  # Judge-Alias
    assert reg["Q2"].value == 4  # Judge-Bewertung als int

    workbook = experiment / "workbook.xlsx"
    assert experiment.is_dir()
    book = openpyxl.load_workbook(workbook)
    assert book["R01"].cell(row=7, column=3).value == "Welche Ableitungsregel nutzt du?"
    assert book["R01"].cell(row=7, column=7).value == 4          # Judge G
    assert book["R01"].cell(row=7, column=5).value is None       # Mensch E unberührt
    assert book["R01"].cell(row=7, column=6).value is None       # Mensch F unberührt
    assert book["R01"].cell(row=2, column=5).value == "tutor-alias"
    assert book["R01"].cell(row=2, column=6).value == "judge-alias"
    book.close()
    assert len((experiment / "tutor_responses.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    assert (experiment / "judge_log.csv").is_file()
    # Ergebnisse und Export liegen jetzt im Auswertungs-Notebook (auswertung.ipynb).
    assert len(list((experiment / "backups").glob("workbook.backup-*.xlsx"))) == 1  # eine je Sitzung (I-05)
    manifest = ex.load_manifest(experiment)
    assert manifest.observed.config_sha256 == "abc"
    assert hashlib.sha256(notebook_env["template"].read_bytes()).hexdigest() == template_before
    assert all(url.endswith(("/health", "/api/evaluation/config")) or url.endswith(
        ("/api/tutor/start", "/api/evaluation/judge")) for _method, url in network.calls)


def test_summary_rated_check_ignores_avg_rows_and_honors_regenerate_switch(monkeypatch, notebook_env, capsys):
    network = _Network()
    monkeypatch.setattr(requests, "get", network.get)
    monkeypatch.setattr(requests, "post", network.post)
    live = _Runner(LIVE_REPLACEMENTS)
    live.run_all()  # Summary erzeugt (unbewertet); Mappe älter als Summary
    summary_cell = live.find("extract_overview_values")
    summary_path = notebook_env["runs"] / "manual" / "exp-demo-001" / "derived" / "workbook_summary.xlsx"

    def cell_output():
        capsys.readouterr()
        live.run(summary_cell)
        return capsys.readouterr().out

    # Unbewertet und nicht stale -> "ist aktuell" (AVG-Zeilen sind keine Bewertungen).
    assert "ist aktuell" in cell_output()
    # Echte Bewertung auf einer Blattzeile -> Summary bleibt unangetastet.
    book = openpyxl.load_workbook(summary_path)
    book["Übersicht"].cell(row=2, column=13, value=3)
    book.save(summary_path)
    assert "bleibt unverändert" in cell_output()
    # Bewertung wieder entfernen und Schalter setzen -> Regenerierung trotz mtime.
    book = openpyxl.load_workbook(summary_path)
    book["Übersicht"].cell(row=2, column=13).value = None
    book.save(summary_path)
    live.namespace["REGENERATE_SUMMARY"] = True
    out = cell_output()
    assert "neu erzeugt" in out
    fresh = openpyxl.load_workbook(summary_path, data_only=True)["Übersicht"]
    assert fresh.cell(row=2, column=13).value is None  # unbewertete Summary neu erzeugt
    # Bewusst gesetzter Schalter ersetzt keine bewertete Summary.
    book = openpyxl.load_workbook(summary_path)
    book["Übersicht"].cell(row=2, column=13, value=5)
    book.save(summary_path)
    live.namespace["REGENERATE_SUMMARY"] = True
    assert "bleibt unverändert" in cell_output()
    assert openpyxl.load_workbook(summary_path, data_only=True)["Übersicht"].cell(row=2, column=13).value == 5


def test_analyze_mode_reads_existing_experiment_without_api(monkeypatch, notebook_env):
    network = _Network()
    monkeypatch.setattr(requests, "get", network.get)
    monkeypatch.setattr(requests, "post", network.post)
    live = _Runner({
        "MODE = 'demo'": "MODE = 'live'",
        "EXECUTE_LIVE = False": "EXECUTE_LIVE = True",
        "CONFIRM_ISOLATED_TUTOR = False": "CONFIRM_ISOLATED_TUTOR = True",
    })
    live.run_all()
    live.namespace["_on_send_all"](None)
    network.calls.clear()

    monkeypatch.setattr(requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("analyze: kein Netz")))
    monkeypatch.setattr(requests, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("analyze: kein Netz")))
    analyze = _Runner({"MODE = 'demo'": "MODE = 'analyze'"})
    analyze.run_all()
    # Phase 3/Ergebnisse/Export liegen im Auswertungs-Notebook; hier bleibt die Summary.
    assert analyze.namespace["summary_path"].is_file()
    assert network.calls == []


LIVE_REPLACEMENTS = {
    "MODE = 'demo'": "MODE = 'live'",
    "EXECUTE_LIVE = False": "EXECUTE_LIVE = True",
    "CONFIRM_ISOLATED_TUTOR = False": "CONFIRM_ISOLATED_TUTOR = True",
}


def _legacy_workbook_bytes(tmp_path: Path) -> bytes:
    """Alte/defekte Mappe (I-01…I-04-Muster): Diagnose-Flag ohne Klammern, Leerzeichen in A6."""
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    overview = workbook.create_sheet("Übersicht")
    overview.cell(row=1, column=2, value="Blatt")
    overview.cell(row=1, column=3, value="Antwort")
    overview.cell(row=1, column=4, value="Status")
    answers = {"R01": "-2*x*sin(x^2+1)", "R02": "-sin(x^2+1)*2*x"}
    statuses = {"R01": "Richtig", "R02": "Falsch"}
    for index, name in enumerate(answers, start=2):
        overview.cell(row=index, column=2, value=name)
        overview.cell(row=index, column=3, value=answers[name])
        overview.cell(row=index, column=4, value=statuses[name])
    for name, answer in answers.items():
        ws = workbook.create_sheet(name)
        ws.cell(row=2, column=1, value=QUESTION)
        ws.cell(row=2, column=2, value=answer)
        if name == "R01":
            ws.cell(row=2, column=3,
                    value='"include_question_text": true,\n"include_student_answer": true,\n'
                          '"include_diagnosis_code": true')
        ws.cell(row=6, column=1, value="Hilfestufe " if name == "R02" else "Hilfestufe")
        ws.cell(row=6, column=3, value="LLM Tutor Antwort")
        ws.cell(row=6, column=4, value="Token (geschätzt)")
        ws.cell(row=6, column=5, value="Bewertung (0-5)")
        ws.cell(row=6, column=6, value="Grund")
        for offset, level in enumerate(range(5)):
            ws.cell(row=7 + offset, column=1, value=level)
    import io

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def test_repair_cell_reports_and_repairs_legacy_workbook_before_resume(monkeypatch, notebook_env):
    network = _Network()
    monkeypatch.setattr(requests, "get", network.get)
    monkeypatch.setattr(requests, "post", network.post)
    live = _Runner(LIVE_REPLACEMENTS)
    live.run_all()  # erstes Init: Ordnerkopie der Vorlage
    experiment = notebook_env["runs"] / "manual" / "exp-demo-001"
    workbook_path = experiment / "workbook.xlsx"
    workbook_path.write_bytes(_legacy_workbook_bytes(notebook_env["tmp"]))

    # Trockenlauf (REPAIR_WORKBOOK_WRITE=False aus den Demo-Defaults): nichts geändert.
    live.run(live.find("EXPERIMENT_ID = "))
    live.run(live.find("repair_workbook"))
    book = openpyxl.load_workbook(workbook_path)
    assert '"include_diagnosis_code": true' in str(book["R01"].cell(row=2, column=3).value)
    book.close()

    # Schreiben: Standardisierung + Spiegelformeln.
    live.namespace["REPAIR_WORKBOOK_WRITE"] = True
    live.run(live.find("repair_workbook"))
    book = openpyxl.load_workbook(workbook_path)
    assert book["R01"].cell(row=2, column=3).value == json.dumps(ex.STANDARD_CONTEXT, indent=2, ensure_ascii=False)
    assert book["R02"].cell(row=6, column=1).value == "Hilfestufe"
    assert book["R01"].cell(row=7, column=5).value == ex.MIRROR_FORMULA.format(column="M", row=2)
    book.close()
    assert len(list((experiment / "backups").glob("workbook.backup-*.xlsx"))) >= 1

    # Resume (Identitätsprüfung) läuft jetzt durch.
    live.run(live.find("init_experiment"))
    manifest = ex.load_manifest(experiment)
    assert manifest.selection.sheets == ["R01", "R02"]
    assert hashlib.sha256(notebook_env["template"].read_bytes()).hexdigest() == \
        hashlib.sha256(ex.DEFAULT_TEMPLATE.read_bytes()).hexdigest()  # Vorlage unberührt


def _provider_fake(monkeypatch, calls):
    """Provider-Zugang und Abruf durch Fakes ersetzen; jeder Abruf wird protokolliert."""
    from datetime import datetime, timezone

    monkeypatch.setattr(ex, "provider_settings", lambda: ("https://prov.test", "tok", "Quelle: test"))

    def fetch(url, token, range_text, timeout):
        now = datetime.now(timezone.utc)
        judge_log_exists = (calls["experiment"] / "judge_log.csv").exists()
        calls["order"].append("judge_log_present" if judge_log_exists else "before_judge")
        attempts = []
        for model in ("tutor-alias", "tutor-alias", "judge-alias", "judge-alias"):
            attempts.append({"status": 200, "usage_tok": 650, "model": model, "provider": "p",
                             "cost_eur": 0.001, "request_id": "r", "time_utc": now.isoformat(), "_ts": now})
        return attempts

    monkeypatch.setattr(ex, "fetch_provider_attempts", fetch)


def test_provider_steps_run_directly_after_their_batch(monkeypatch, notebook_env):
    import csv as _csv

    network = _Network()
    monkeypatch.setattr(requests, "get", network.get)
    monkeypatch.setattr(requests, "post", network.post)
    calls = {"order": [], "experiment": notebook_env["runs"] / "manual" / "exp-demo-001"}
    _provider_fake(monkeypatch, calls)

    runner = _Runner({
        **LIVE_REPLACEMENTS,
        "TRANSFER_PROVIDER_USAGE_TUTOR = False": "TRANSFER_PROVIDER_USAGE_TUTOR = True",
        "TRANSFER_PROVIDER_USAGE_JUDGE = False": "TRANSFER_PROVIDER_USAGE_JUDGE = True",
    })
    runner.run_all()
    runner.namespace["_on_send_all"](None)
    runner.namespace["_on_judge_run"](None)

    # Tutor-Abgleich läuft vor dem Judge-Batch, Judge-Abgleich danach.
    assert calls["order"] == ["before_judge", "judge_log_present"]
    provider_log = calls["experiment"] / "provider_usage_log.csv"
    assert provider_log.is_file()
    with provider_log.open(encoding="utf-8-sig") as handle:
        rows = [row for row in _csv.DictReader(handle, delimiter=";")]
    tutor_rows = [row for row in rows if row["quelle"] == "tutor"]
    judge_rows = [row for row in rows if row["quelle"] == "judge"]
    assert sum(1 for row in tutor_rows if row["matched_blatt"]) == 2
    assert sum(1 for row in judge_rows if row["matched_blatt"]) == 2
    assert {row["excel_status"] for row in tutor_rows if row["matched_blatt"]} == {"in_excel_geschrieben"}
    # Tutor-Abgleich hat Spalte D der Mappe mit Tokens und EUR überschrieben.
    book = openpyxl.load_workbook(calls["experiment"] / "workbook.xlsx")
    assert book["R01"].cell(row=7, column=4).value == "650 (€0.001000)"
    assert book["R02"].cell(row=7, column=4).value == "650 (€0.001000)"
    assert book["R01"].cell(row=6, column=4).value == "Token Antwort (gemessen)"
    book.close()


def test_provider_steps_off_by_default_never_touch_provider(monkeypatch, notebook_env):
    network = _Network()
    monkeypatch.setattr(requests, "get", network.get)
    monkeypatch.setattr(requests, "post", network.post)
    calls = {"order": [], "experiment": notebook_env["runs"] / "manual" / "exp-demo-001"}
    _provider_fake(monkeypatch, calls)

    runner = _Runner(LIVE_REPLACEMENTS)
    runner.run_all()
    runner.namespace["_on_send_all"](None)
    runner.namespace["_on_judge_run"](None)
    assert calls["order"] == []
    assert not (calls["experiment"] / "provider_usage_log.csv").exists()


def test_judge_provider_step_can_be_enabled_alone(monkeypatch, notebook_env):
    import csv as _csv

    network = _Network()
    monkeypatch.setattr(requests, "get", network.get)
    monkeypatch.setattr(requests, "post", network.post)
    calls = {"order": [], "experiment": notebook_env["runs"] / "manual" / "exp-demo-001"}
    _provider_fake(monkeypatch, calls)

    runner = _Runner({**LIVE_REPLACEMENTS,
                      "TRANSFER_PROVIDER_USAGE_JUDGE = False": "TRANSFER_PROVIDER_USAGE_JUDGE = True"})
    runner.run_all()
    runner.namespace["_on_send_all"](None)
    assert calls["order"] == []  # Tutor-Schalter aus: kein Abgleich nach dem Tutor-Batch
    runner.namespace["_on_judge_run"](None)
    assert calls["order"] == ["judge_log_present"]
    assert (calls["experiment"] / "provider_usage_log.csv").is_file()
    with (calls["experiment"] / "provider_usage_log.csv").open(encoding="utf-8-sig") as handle:
        assert {row["quelle"] for row in _csv.DictReader(handle, delimiter=";")} == {"judge"}


def test_provider_failure_does_not_hide_batch_result(monkeypatch, notebook_env, capsys):
    network = _Network()
    monkeypatch.setattr(requests, "get", network.get)
    monkeypatch.setattr(requests, "post", network.post)
    monkeypatch.setattr(ex, "provider_settings", lambda: (None, None, "fehlende Konfiguration: PROVIDER_MANAGEMENT_API_URL"))

    runner = _Runner({**LIVE_REPLACEMENTS,
                      "TRANSFER_PROVIDER_USAGE_TUTOR = False": "TRANSFER_PROVIDER_USAGE_TUTOR = True"})
    runner.run_all()
    runner.namespace["_on_send_all"](None)
    experiment = notebook_env["runs"] / "manual" / "exp-demo-001"
    assert len((experiment / "tutor_responses.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    assert "Provider-Abgleich (tutor) nicht möglich" in capsys.readouterr().out
