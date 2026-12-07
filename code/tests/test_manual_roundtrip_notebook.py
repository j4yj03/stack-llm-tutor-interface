"""Offline-Tests für die manuellen Notebooks (Excel → Tutor → Excel, LLM-Bewertung)."""

import json
from pathlib import Path

import pytest
import requests

from evaluation.models import PROFILE_FLAG_NAMES

NOTEBOOK_PATH = Path("evaluation") / "notebooks" / "manuelle_runde.ipynb"
LLM_NOTEBOOK_PATH = Path("evaluation") / "notebooks" / "llm_bewertung.ipynb"

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None

pytestmark = [
    pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert"),
    pytest.mark.skipif(NOTEBOOK_PATH.exists() is False, reason="Notebook fehlt"),
]

CONTEXT_FLAGS = {
    name: name in ("include_question_text", "include_student_answer")
    for name in PROFILE_FLAG_NAMES
}
SYSTEM_PROMPT = "SYSTEM-PROMPT-FIXTURE"


def _build_workbook(path: Path, with_hints: bool = False) -> None:
    workbook = openpyxl.Workbook()
    overview = workbook.active
    overview.title = "Übersicht"
    for column, header in enumerate(
        ["#", "Blatt", "Studierendenantwort", "STACK-Status", "Punkte",
         "Fehlerklasse (Hypothese)", "Kontrolle", "Erwartung an Tutor (Stufe 0)", "Notiz"],
        start=1,
    ):
        overview.cell(row=1, column=column, value=header)
    overview_data = [
        ("R01", "-2*x*sin(x^2+1)", "Richtig", 1.0),
        ("R02", "-sin(2*x)", "Falsch", 0.0),
        ("R03", "", "", None),
    ]
    for row, (blatt, antwort, status, punkte) in enumerate(overview_data, start=2):
        overview.cell(row=row, column=2, value=blatt)
        overview.cell(row=row, column=3, value=antwort)
        overview.cell(row=row, column=4, value=status or None)
        overview.cell(row=row, column=5, value=punkte)
    for name, answer in (("R01", "-2*x*sin(x^2+1)"), ("R02", "-sin(2*x)"), ("R03", "")):
        sheet = workbook.create_sheet(name)
        for column, header in enumerate(
            ["Aufgabe f(x)", "Studierenden Antwort Moodle", "Kontext", "LLM Systempromt"],
            start=1,
        ):
            sheet.cell(row=1, column=column, value=header)
        sheet.cell(row=2, column=1,
                   value="Gegeben ist die Funktion f(x)=cos(x^2+1). Differenzieren Sie f einmal nach x.")
        sheet.cell(row=2, column=2, value=answer or None)
        sheet.cell(row=2, column=3, value=json.dumps(CONTEXT_FLAGS))
        sheet.cell(row=2, column=4, value=SYSTEM_PROMPT)
        for column, header in enumerate(
            ["Hilfestufe", None, "LLM Tutor Antwort", "Bewertung (0-5)", "Grund"],
            start=1,
        ):
            if header is not None:
                sheet.cell(row=6, column=column, value=header)
        if with_hints and answer:
            sheet.cell(row=7, column=1, value=0)
            sheet.cell(row=7, column=3, value="Tutorantwort Stufe 0 für " + name)
            sheet.cell(row=8, column=1, value=1)
            sheet.cell(row=8, column=3, value="Tutorantwort Stufe 1 für " + name)
    workbook.save(path)


class _FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP " + str(self.status_code))


def _tutor_transport(state):
    def request(self, method, url, **kwargs):
        method = (method or "").upper()
        state["calls"].append((method, url, kwargs.get("json")))
        if method == "GET" and url.endswith("/health"):
            return _FakeResponse(200, {
                "status": "ok", "default_model": "test-model",
                "config_sha256": "abc123", "tasks_loaded": 2,
                "hint_policy": {"0": {}, "1": {}, "2": {}, "3": {}, "4": {}},
            })
        if method == "POST" and url.endswith("/api/tutor/start"):
            payload = kwargs.get("json") or {}
            level = payload.get("hint_level")
            return _FakeResponse(200, {
                "chat_id": "mock-chat-" + str(len(state["calls"])),
                "hint": "Mock-Hinweis Stufe " + str(level),
                "model": "test-model", "config_sha256": "abc123",
                "hint_level": level, "llm_operations": 1,
            })
        return _FakeResponse(404, {"detail": "not found"})
    return request


def _execute(monkeypatch, overrides):
    pytest.importorskip("pandas")
    pytest.importorskip("ipywidgets")
    document = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
    namespace = {"__name__": "__main__"}
    for cell in document["cells"]:
        if cell["cell_type"] != "code":
            continue
        source = cell["source"]
        source = source if isinstance(source, str) else "".join(source)
        exec(compile(source, str(NOTEBOOK_PATH) + "#" + cell["id"], "exec"), namespace)
        if cell["id"] == "configuration" and overrides:
            namespace.update(overrides)
    return namespace, document


def test_demo_mode_runs_offline_without_writes(monkeypatch, tmp_path):
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source)
    before = source.read_bytes()

    def forbid_network(*args, **kwargs):
        pytest.fail("Demo-Modus darf keinen Netzwerkaufruf machen")

    monkeypatch.setattr(requests.sessions.Session, "request", forbid_network)
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "demo",
        "EXCEL_FILE": source,
        "LOG_FILE": tmp_path / "log.csv",
    })
    plan = namespace["plan_df"]
    assert int(plan["sendbar"].sum()) == 2
    assert set(plan["Blatt"]) == {"R01", "R02", "R03"}

    outcome, detail = namespace["send_tutor"]("R01", 0)
    assert outcome == "demo"
    assert detail["hint_level"] == 0
    assert detail["stack"]["student_answer"] == "-2*x*sin(x^2+1)"
    assert detail["stack"]["question_id"] == namespace["QUESTION_ID"]
    assert detail["context_options"]["include_question_text"] is True
    assert detail["context_options"]["include_score"] is False
    assert source.read_bytes() == before
    assert not (tmp_path / "log.csv").exists()
    outcome, detail = namespace["send_tutor"]("R03", 0)
    assert outcome == "skipped_empty"
    frame = namespace["run_batch"](levels=[0, 1])
    assert frame.empty


def test_live_roundtrip_writes_rows_and_preserves_ratings(monkeypatch, tmp_path):
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source)
    state = {"calls": []}
    monkeypatch.setattr(requests.sessions.Session, "request", _tutor_transport(state))
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "LOG_FILE": tmp_path / "log.csv",
        "LEVELS": [0, 1],
        "MODEL": "",
        "MAKE_BACKUP": True,
    })
    assert namespace["HEALTH"]["config_sha256"] == "abc123"

    frame = namespace["run_batch"](sheets=["R01", "R02"], levels=[0, 1])
    results = {(row.Blatt, row.Stufe): row.Ergebnis for row in frame.itertuples()}
    assert results == {
        ("R01", 0): "written", ("R01", 1): "written",
        ("R02", 0): "written", ("R02", 1): "written",
    }
    workbook = openpyxl.load_workbook(source)
    sheet = workbook["R01"]
    assert sheet.cell(row=7, column=1).value == 0
    assert sheet.cell(row=7, column=3).value == "Mock-Hinweis Stufe 0"
    assert sheet.cell(row=8, column=1).value == 1
    assert sheet.cell(row=8, column=3).value == "Mock-Hinweis Stufe 1"
    assert sheet.cell(row=7, column=4).value is None
    assert sheet.cell(row=7, column=5).value is None
    workbook.close()

    frame = namespace["run_batch"](sheets=["R01", "R02"], levels=[0, 1])
    assert set(frame["Ergebnis"]) == {"skipped_filled"}

    workbook = openpyxl.load_workbook(source)
    sheet = workbook["R01"]
    sheet.cell(row=7, column=4, value=3)
    sheet.cell(row=7, column=5, value="Testgrund")
    workbook.save(source)
    workbook.close()

    outcome, detail = namespace["send_tutor"]("R01", 0, replace_if_filled=True)
    assert outcome == "written"
    workbook = openpyxl.load_workbook(source)
    sheet = workbook["R01"]
    assert sheet.cell(row=7, column=4).value == 3
    assert sheet.cell(row=7, column=5).value == "Testgrund"
    assert sheet.cell(row=7, column=3).value == "Mock-Hinweis Stufe 0"
    workbook.close()

    log = (tmp_path / "log.csv").read_text(encoding="utf-8-sig")
    assert log.count("written") == 5
    assert "config_sha256" in log and "antwort_sha256" in log
    backups = list(tmp_path.glob("arbogen.backup-*.xlsx"))
    assert len(backups) == 1
    post_calls = [call for call in state["calls"] if call[0] == "POST"]
    assert len(post_calls) == 5
    assert all(call[2]["chat_id"] is None for call in post_calls)
    assert all(call[2]["context_options"] == CONTEXT_FLAGS for call in post_calls)


def test_http_error_writes_nothing(monkeypatch, tmp_path):
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source)
    state = {"calls": []}
    fallback = _tutor_transport(state)

    def failing(self, method, url, **kwargs):
        if (method or "").upper() == "POST":
            return _FakeResponse(500, {"detail": "kaputt"})
        return fallback(self, method, url, **kwargs)

    monkeypatch.setattr(requests.sessions.Session, "request", failing)
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "LOG_FILE": tmp_path / "log.csv",
        "MAKE_BACKUP": False,
    })
    outcome, detail = namespace["send_tutor"]("R01", 0)
    assert outcome == "error"
    assert "HTTP 500" in detail
    workbook = openpyxl.load_workbook(source)
    assert workbook["R01"].cell(row=7, column=3).value is None
    assert workbook["R01"].cell(row=7, column=1).value is None
    workbook.close()
    log = (tmp_path / "log.csv").read_text(encoding="utf-8-sig")
    assert log.count("error") == 1


def test_live_requires_explicit_execution(monkeypatch, tmp_path):
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source)

    def forbid_network(*args, **kwargs):
        pytest.fail("Ohne EXECUTE_LIVE darf kein Netzwerkaufruf passieren")

    monkeypatch.setattr(requests.sessions.Session, "request", forbid_network)
    with pytest.raises(ValueError, match="EXECUTE_LIVE"):
        _execute(monkeypatch, overrides={
            "MODE": "live",
            "EXECUTE_LIVE": False,
            "EXCEL_FILE": source,
            "LOG_FILE": tmp_path / "log.csv",
        })


@pytest.mark.skipif(
    not Path("..", "docs", "eval", "manuell_erstantworten",
             "real_klausur_erstantworten.xlsx").exists(),
    reason="Reales Arbeitsbuch liegt nicht im Workspace",
)
def test_real_workbook_plan_is_read_only():
    """Demo-Plan über die reale Mappe: read-only, keine Netzwerknutzung."""
    import hashlib

    real = Path("..", "docs", "eval", "manuell_erstantworten",
                "real_klausur_erstantworten.xlsx")
    before = hashlib.sha256(real.read_bytes()).hexdigest()
    document = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
    namespace = {"__name__": "__main__"}

    def forbid_network(*args, **kwargs):
        pytest.fail("Demo-Plan darf keinen Netzwerkaufruf machen")

    saved_request = requests.sessions.Session.request
    requests.sessions.Session.request = forbid_network
    try:
        for cell in document["cells"]:
            if cell["cell_type"] != "code":
                continue
            source = cell["source"]
            source = source if isinstance(source, str) else "".join(source)
            exec(compile(source, str(NOTEBOOK_PATH) + "#" + cell["id"], "exec"), namespace)
            if cell["id"] == "configuration":
                namespace.update({
                    "MODE": "demo", "EXECUTE_LIVE": False,
                    "EXCEL_FILE": real,
                    "LOG_FILE": Path("/tmp/opencode") / "must-not-exist.csv",
                })
        assert int(namespace["plan_df"]["sendbar"].sum()) == 31
        # Der Demo-Aufruf darf niemals Netz oder Schreibzugriff nutzen; die
        # Fuellzustandsverteilung der realen Mappe ist Nutzerbesitz.
        outcome, _detail = namespace["send_tutor"]("R02", 0, replace_if_filled=True)
        assert outcome == "demo"
    finally:
        requests.sessions.Session.request = saved_request
    assert hashlib.sha256(real.read_bytes()).hexdigest() == before


def _execute_notebook(monkeypatch, overrides, notebook_path, config_id="configuration"):
    pytest.importorskip("pandas")
    pytest.importorskip("ipywidgets")
    document = json.loads(Path(notebook_path).read_text(encoding="utf-8"))
    namespace = {"__name__": "__main__"}
    for cell in document["cells"]:
        if cell["cell_type"] != "code":
            continue
        source = cell["source"]
        source = source if isinstance(source, str) else "".join(source)
        exec(compile(source, str(notebook_path) + "#" + cell["id"], "exec"), namespace)
        if cell["id"] == config_id and overrides:
            namespace.update(overrides)
    return namespace, document


@pytest.mark.skipif(openpyxl is None or not LLM_NOTEBOOK_PATH.exists(),
                    reason="openpyxl oder Notebook nicht verfügbar")
def test_llm_notebook_demo_runs_offline(monkeypatch, tmp_path):
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_hints=True)
    before = source.read_bytes()

    def forbid_network(*args, **kwargs):
        pytest.fail("Demo-Modus darf keinen Netzwerkaufruf machen")

    monkeypatch.setattr(requests.sessions.Session, "request", forbid_network)
    namespace, _document = _execute_notebook(monkeypatch, {
        "MODE": "demo",
        "EXCEL_FILE": source,
        "TASK_FILE": Path("tasks") / "ableitung_kettenregel_cos_002.json",
        "HYPOTHESES_FILE": tmp_path / "fehlt.json",
    }, LLM_NOTEBOOK_PATH)
    assert namespace["pending"] == 4
    result = namespace["run_judge"](limit=2)
    assert result["mode"] == "offline"
    assert result["targets_total"] == 4
    assert source.read_bytes() != before  # Spaltenkoepfe F/G wurden ergänzt
    results_df = namespace["load_results"]()
    assert len(results_df) == 4
    assert results_df["LLM"].isna().all()


@pytest.mark.skipif(openpyxl is None or not LLM_NOTEBOOK_PATH.exists(),
                    reason="openpyxl oder Notebook nicht verfügbar")
def test_llm_notebook_live_writes_and_compares_with_human(monkeypatch, tmp_path):
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_hints=True)
    monkeypatch.setenv("TUTOR_EVALUATION_TOKEN", "private-test-token")
    state = {"calls": []}
    fallback = _tutor_transport(state)

    def transport(self, method, url, **kwargs):
        method = (method or "").upper()
        if method == "GET" and url.endswith("/api/evaluation/config"):
            return _FakeResponse(200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": "manual-judge-1.0",
                "judge_model": "judge-alias",
                "configuration": {"hint_policy": {
                    str(level): {"name": "s", "goal": "g", "may_include": [], "must_not_include": [],
                                 "max_words": 70, "include_solution_steps": False,
                                 "include_final_answer": False}
                    for level in range(5)}},
            })
        if method == "POST" and url.endswith("/api/evaluation/manual-judge"):
            payload = kwargs.get("json") or {}
            bewertung = 5 if payload["expected_correctness"] == "correct" else 0
            return _FakeResponse(200, {
                "manual_judgement": {"bewertung": bewertung,
                                     "begruendung": "B-" + payload["review_id"]},
                "judge_model": "judge-alias", "config_sha256": "abc",
                "manual_judge_rule_id": "manual-judge-1.0",
            })
        return fallback(self, method, url, **kwargs)

    monkeypatch.setattr(requests.sessions.Session, "request", transport)
    namespace, _document = _execute_notebook(monkeypatch, {
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "TASK_FILE": Path("tasks") / "ableitung_kettenregel_cos_002.json",
        "HYPOTHESES_FILE": tmp_path / "fehlt.json",
        "MAKE_BACKUP": False,
    }, LLM_NOTEBOOK_PATH)
    result = namespace["run_judge"]()
    assert result["written"] == 4
    assert result["errors"] == 0

    # Menschliche Bewertung (D/E) im Anschluss eintragen:
    workbook = openpyxl.load_workbook(source)
    workbook["R01"].cell(row=7, column=4, value=5)
    workbook["R01"].cell(row=8, column=4, value=1)
    workbook["R02"].cell(row=7, column=4, value=0)
    workbook.save(source)
    workbook.close()

    results_df = namespace["load_results"]()
    both = results_df[results_df["Human"].notna()]
    assert len(both) == 3
    assert set(both["LLM"]) == {5, 0}
    assert (both["LLM"] - both["Human"]).abs().sum() == 4
