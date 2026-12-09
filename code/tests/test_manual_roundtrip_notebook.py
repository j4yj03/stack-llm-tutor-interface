"""Offline-Tests für die manuellen Notebooks (Excel → Tutor → Excel, LLM-Bewertung)."""

import json
from datetime import datetime, timedelta, timezone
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


def _build_workbook(path: Path, with_hints: bool = False, with_levels: bool = False) -> None:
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
            ["Aufgabe f(x)", "Studierenden Antwort Moodle", "Kontext", "Tutor LLM Systempromt"],
            start=1,
        ):
            sheet.cell(row=1, column=column, value=header)
        sheet.cell(row=2, column=1,
                   value="Gegeben ist die Funktion f(x)=cos(x^2+1). Differenzieren Sie f einmal nach x.")
        sheet.cell(row=2, column=2, value=answer or None)
        sheet.cell(row=2, column=3, value=json.dumps(CONTEXT_FLAGS))
        sheet.cell(row=2, column=4, value=SYSTEM_PROMPT)
        for column, header in enumerate(
            ["Hilfestufe", "Hilfestufen Promt", "LLM Tutor Antwort", "Token (geschätzt)", "Bewertung (0-5)", "Grund"],
            start=1,
        ):
            if header is not None:
                sheet.cell(row=6, column=column, value=header)
        if with_hints and answer:
            sheet.cell(row=7, column=1, value=0)
            sheet.cell(row=7, column=3, value="Tutorantwort Stufe 0 für " + name)
            sheet.cell(row=8, column=1, value=1)
            sheet.cell(row=8, column=3, value="Tutorantwort Stufe 1 für " + name)
        elif with_levels and answer:
            # Stufenzeilen ohne Tutorantwort (z. B. nach Rueckkopie/Backup).
            sheet.cell(row=7, column=1, value=0)
            sheet.cell(row=8, column=1, value=1)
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
                "prompt_messages": [
                    {"role": "system", "content": (
                        "Du bist ein Mathematik-Tutor fuer Studierende.\n\n"
                        "AKTUELLE HILFESTUFE:\n" + str(level) + " - Teststufe\n\n"
                        "ZIEL:\nTestziel Stufe " + str(level) + "\n\n"
                        "ERLAUBT:\n- Konzept-Hinweis\n\n"
                        "NICHT ERLAUBT:\n- vollstaendige Musterloesung\n\n"
                        "ALLGEMEINE REGELN:\n"
                        "- STACK ist die massgebliche mathematische Bewertungsinstanz.\n"
                        "- Verwende hoechstens 70 Woerter."
                    )},
                    {"role": "user", "content": "konzext"},
                ],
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
    base_prompt = sheet.cell(row=2, column=4).value
    assert base_prompt.startswith("Du bist ein Mathematik-Tutor")
    assert "ALLGEMEINE REGELN" in base_prompt
    assert "AKTUELLE HILFESTUFE" not in base_prompt
    assert "Woerter" not in base_prompt
    level_prompt = sheet.cell(row=7, column=2).value
    assert "AKTUELLE HILFESTUFE" in level_prompt
    assert "Verwende hoechstens 70 Woerter" in level_prompt
    assert "Du bist ein Mathematik-Tutor" not in level_prompt
    assert "Teststufe" in sheet.cell(row=8, column=2).value
    assert sheet.cell(row=8, column=1).value == 1
    assert sheet.cell(row=8, column=3).value == "Mock-Hinweis Stufe 1"
    assert sheet.cell(row=1, column=5).value == "Tutor LLM"
    assert sheet.cell(row=2, column=5).value == "test-model"
    # Startup-Fuellung: E2 steht auf allen Rxx-Blaettern, auch ohne gesendete Antwort.
    assert workbook["R03"].cell(row=1, column=5).value == "Tutor LLM"
    assert workbook["R03"].cell(row=2, column=5).value == "test-model"
    assert sheet.cell(row=7, column=4).value == 5  # Token-Schaetzung von 20 Zeichen
    assert sheet.cell(row=7, column=5).value is None
    assert sheet.cell(row=7, column=6).value is None
    workbook.close()

    frame = namespace["run_batch"](sheets=["R01", "R02"], levels=[0, 1])
    assert set(frame["Ergebnis"]) == {"skipped_filled"}

    workbook = openpyxl.load_workbook(source)
    sheet = workbook["R01"]
    sheet.cell(row=7, column=5, value=3)
    sheet.cell(row=7, column=6, value="Testgrund")
    workbook.save(source)
    workbook.close()

    outcome, detail = namespace["send_tutor"]("R01", 0, replace_if_filled=True)
    assert outcome == "written"
    workbook = openpyxl.load_workbook(source)
    sheet = workbook["R01"]
    assert sheet.cell(row=7, column=5).value == 3
    assert sheet.cell(row=7, column=6).value == "Testgrund"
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
    # Vorher gesetzter Umgebungswert hat Vorrang: der Notebook-Bootstrap darf
    # den echten Token aus code/.env nicht dauerhaft in os.environ schreiben.
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")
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
    # I-08: der Offline-Plan ist read-only; Spaltenköpfe werden erst live geschrieben.
    assert source.read_bytes() == before
    results_df = namespace["load_results"]()
    assert len(results_df) == 4
    assert results_df["LLM"].isna().all()


@pytest.mark.skipif(openpyxl is None or not LLM_NOTEBOOK_PATH.exists(),
                    reason="openpyxl oder Notebook nicht verfügbar")
def test_llm_notebook_live_writes_and_compares_with_human(monkeypatch, tmp_path):
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_hints=True)
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")
    state = {"calls": []}
    fallback = _tutor_transport(state)

    def transport(self, method, url, **kwargs):
        method = (method or "").upper()
        if method == "GET" and url.endswith("/api/evaluation/config"):
            return _FakeResponse(200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": "manual-judge-1.1",
                "judge_parameters": {"max_tokens": 3000},
                "judge_model": "judge-alias",
                "configuration": {
                    "hint_policy": {
                        str(level): {"name": "s", "goal": "g", "may_include": [], "must_not_include": [],
                                     "max_words": 70, "include_solution_steps": False,
                                     "include_final_answer": False}
                        for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
            })
        if method == "POST" and url.endswith("/api/evaluation/manual-judge"):
            payload = kwargs.get("json") or {}
            bewertung = 5 if payload["expected_correctness"] == "correct" else 0
            return _FakeResponse(200, {
                "manual_judgement": {"bewertung": bewertung,
                                     "begruendung": "B-" + payload["review_id"]},
                "judge_model": "judge-alias", "config_sha256": "abc",
                "manual_judge_rule_id": "manual-judge-1.1",
            "judge_parameters": {"max_tokens": 3000},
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
    workbook["R01"].cell(row=7, column=5, value=5)
    workbook["R01"].cell(row=8, column=5, value=1)
    workbook["R02"].cell(row=7, column=5, value=0)
    workbook.save(source)
    workbook.close()

    results_df = namespace["load_results"]()
    both = results_df[results_df["Human"].notna()]
    assert len(both) == 3
    assert set(both["LLM"]) == {5, 0}
    assert (both["LLM"] - both["Human"]).abs().sum() == 4

def _provider_logs_transport(state, stamp):
    """Mock fuer GET /manage/logs: paginierte Traces mit Versuchen um `stamp`."""
    fallback = _tutor_transport(state)

    def attempt(delta, status=200, tokens=853, cost=0.000228):
        return {
            "timestamp": (stamp - delta).isoformat(),
            "status": status, "provider": "arkane", "model": "glm-test",
            "error_message": None if status == 200 else "kaputt",
            "tokens": tokens, "cost": cost, "key_name": "thesis-key", "team_id": None,
        }

    def transport(self, method, url, **kwargs):
        method = (method or "").upper()
        if method == "GET" and url.endswith("/manage/logs"):
            state["calls"].append(("GET", url, kwargs.get("params", {}).get("page")))
            assert (kwargs.get("headers") or {}).get("Authorization") == "Bearer provider-secret"
            page = int((kwargs.get("params") or {}).get("page", 1))
            if page == 1:
                return _FakeResponse(200, {
                    "from": stamp.isoformat(), "until": stamp.isoformat(),
                    "page": 1, "limit": 100, "has_more": True,
                    "rows": [{"request_id": "req-1", "user_id": None, "user_email": None,
                              "attempts": [
                                  attempt(timedelta(0)),
                                  attempt(timedelta(seconds=1), status=500, tokens=0, cost=None),
                              ]}],
                })
            return _FakeResponse(200, {
                "from": stamp.isoformat(), "until": stamp.isoformat(),
                "page": 2, "limit": 100, "has_more": False,
                "rows": [{"request_id": "req-2", "user_id": None, "user_email": None,
                          "attempts": [attempt(timedelta(hours=1), tokens=900, cost=0.000230)]}],
            })
        return fallback(self, method, url, **kwargs)

    return transport


def test_provider_usage_api_transfer_writes_real_tokens(monkeypatch, tmp_path):
    """Provider-Historie kommt aus der Management-API und wird in Spalte D übertragen."""
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_hints=True)
    log_csv = tmp_path / "log.csv"
    stamp = datetime.now(timezone.utc)
    header = ("timestamp_utc;blatt;hilfestufe;outcome;model_requested;model_returned;"
              "chat_id;config_sha256;antwort_sha256;http_status;fehler\n")
    log_csv.write_text(
        header + stamp.isoformat() + ";R01;0;written;server_default;glm-test;chat-1;abc;hash;200;\n"
        + (stamp - timedelta(seconds=1)).isoformat()
        + ";R01;1;error;server_default;glm-test;chat-2;abc;hash;500;kaputt\n",
        encoding="utf-8-sig",
    )
    state = {"calls": []}
    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_URL", "https://provider.example/v1")
    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_TOKEN", "provider-secret")
    monkeypatch.setattr(
        requests.sessions.Session, "request", _provider_logs_transport(state, stamp))
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "LOG_FILE": log_csv,
        "MAKE_BACKUP": False,
    })
    result = namespace["transfer_provider_usage"](log_file=log_csv, transfer=True)
    assert result["source"] == "api"
    assert result["attempts"] == 3
    # Nur Status-200-Versuche werden gematcht; der 500er-Versuch bleibt draussen.
    assert result["matched"] == 1
    assert result["transferred"] == 1  # die 'error'-Logzeile wird nicht übertragen
    assert result["skipped_no_answer"] == 0
    workbook = openpyxl.load_workbook(source)
    assert workbook["R01"].cell(row=7, column=4).value == "853 (€0.000228)"
    assert workbook["R01"].cell(row=6, column=4).value == "Token (gemessen)"
    workbook.close()
    report = (tmp_path / "log.provider_usage.csv").read_text(encoding="utf-8")
    assert "R01" in report and "arkane" in report
    assert "provider-secret" not in report
    # Paginierung: beide Seiten wurden abgerufen (Auto-Aufruf plus Explizitaufruf).
    pages = [call[2] for call in state["calls"] if call[0] == "GET"
             and str(call[1]).endswith("/manage/logs")]
    assert 2 in pages


def test_provider_usage_skips_rows_without_tutor_answer(monkeypatch, tmp_path):
    """Provider-Infos landen nur in Zeilen mit vorhandener Tutorantwort (Spalte C).

    Ein 'written'-Logeintrag kann aelter sein als der Mappenstand (z. B. nach
    Rueckkopie/Backup): ohne Antwortzelle wird der Tokenwert nicht geschrieben.
    """
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_levels=True)  # Stufenzeilen ohne Tutorantwort
    log_csv = tmp_path / "log.csv"
    stamp = datetime.now(timezone.utc)
    header = ("timestamp_utc;blatt;hilfestufe;outcome;model_requested;model_returned;"
              "chat_id;config_sha256;antwort_sha256;http_status;fehler\n")
    log_csv.write_text(
        header + stamp.isoformat() + ";R01;0;written;server_default;glm-test;chat-1;abc;hash;200;\n",
        encoding="utf-8-sig",
    )
    state = {"calls": []}
    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_URL", "https://provider.example/v1")
    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_TOKEN", "provider-secret")
    monkeypatch.setattr(
        requests.sessions.Session, "request", _provider_logs_transport(state, stamp))
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "LOG_FILE": log_csv,
        "MAKE_BACKUP": False,
    })
    result = namespace["transfer_provider_usage"](log_file=log_csv, transfer=True)
    assert result["matched"] == 1
    assert result["transferred"] == 0
    assert result["skipped_no_answer"] == 1
    workbook = openpyxl.load_workbook(source)
    assert workbook["R01"].cell(row=7, column=4).value is None
    # Ohne geschriebenen Messwert bleibt der Spaltenkopf unveraendert.
    assert workbook["R01"].cell(row=6, column=4).value == "Token (geschätzt)"
    workbook.close()


def test_provider_usage_reports_model_mismatch_without_transfer(monkeypatch, tmp_path):
    """Versuch mit abweichendem Modell bleibt unzugeordnet (Befund 2 vom
    2026-12-08: Cross-Match glm-5.3-flash vs. qwen3.8-27b wird nicht still
    uebertragen); der Bericht nennt die Logzeile des Zeitfensters."""
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_hints=True)
    log_csv = tmp_path / "log.csv"
    stamp = datetime.now(timezone.utc)
    header = ("timestamp_utc;blatt;hilfestufe;outcome;model_requested;model_returned;"
              "chat_id;config_sha256;antwort_sha256;http_status;fehler\n")
    log_csv.write_text(
        header + stamp.isoformat() + ";R01;0;written;server_default;qwen-test;chat-1;abc;hash;200;\n",
        encoding="utf-8-sig",
    )
    state = {"calls": []}
    fallback = _tutor_transport(state)

    def transport(self, method, url, **kwargs):
        method = (method or "").upper()
        if method == "GET" and url.endswith("/manage/logs"):
            return _FakeResponse(200, {
                "page": 1, "limit": 100, "has_more": False,
                "rows": [{"request_id": "req-1", "user_id": None, "user_email": None,
                          "attempts": [{
                              "timestamp": stamp.isoformat(),
                              "status": 200, "provider": "entrim", "model": "glm-test",
                              "error_message": None, "tokens": 308055,
                              "cost": 0.006328, "key_name": "thesis-key",
                          }]}],
            })
        return fallback(self, method, url, **kwargs)

    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_URL", "https://provider.example/v1")
    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_TOKEN", "provider-secret")
    monkeypatch.setattr(requests.sessions.Session, "request", transport)
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "LOG_FILE": log_csv,
        "MAKE_BACKUP": False,
    })
    result = namespace["transfer_provider_usage"](log_file=log_csv, transfer=True)
    assert result["matched"] == 0
    assert result["model_mismatch"] == 1
    assert result["transferred"] == 0
    assert result["skipped_no_answer"] == 0
    workbook = openpyxl.load_workbook(source)
    assert workbook["R01"].cell(row=7, column=4).value is None
    assert workbook["R01"].cell(row=6, column=4).value == "Token (geschätzt)"
    workbook.close()
    report = (tmp_path / "log.provider_usage.csv").read_text(encoding="utf-8")
    assert "abweichend" in report
    assert "R01" in report and "qwen-test" in report


def test_provider_usage_transfers_unknown_model_match(monkeypatch, tmp_path):
    """Fehlendes Modell auf einer Seite bleibt 'unbekannt' und blockiert den
    Transfer nicht (die Antwortzellen-Sperre bleibt die harte Grenze)."""
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_hints=True)
    log_csv = tmp_path / "log.csv"
    stamp = datetime.now(timezone.utc)
    header = ("timestamp_utc;blatt;hilfestufe;outcome;model_requested;model_returned;"
              "chat_id;config_sha256;antwort_sha256;http_status;fehler\n")
    log_csv.write_text(
        header + stamp.isoformat() + ";R01;0;written;server_default;;chat-1;abc;hash;200;\n",
        encoding="utf-8-sig",
    )
    state = {"calls": []}
    fallback = _tutor_transport(state)

    def transport(self, method, url, **kwargs):
        method = (method or "").upper()
        if method == "GET" and url.endswith("/manage/logs"):
            return _FakeResponse(200, {
                "page": 1, "limit": 100, "has_more": False,
                "rows": [{"request_id": "req-1", "user_id": None, "user_email": None,
                          "attempts": [{
                              "timestamp": stamp.isoformat(),
                              "status": 200, "provider": "arkane", "model": "glm-test",
                              "error_message": None, "tokens": 853,
                              "cost": 0.000228, "key_name": "thesis-key",
                          }]}],
            })
        return fallback(self, method, url, **kwargs)

    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_URL", "https://provider.example/v1")
    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_TOKEN", "provider-secret")
    monkeypatch.setattr(requests.sessions.Session, "request", transport)
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "LOG_FILE": log_csv,
        "MAKE_BACKUP": False,
    })
    result = namespace["transfer_provider_usage"](log_file=log_csv, transfer=True)
    assert result["matched"] == 1
    assert result["model_mismatch"] == 0
    assert result["transferred"] == 1
    workbook = openpyxl.load_workbook(source)
    assert workbook["R01"].cell(row=7, column=4).value == "853 (€0.000228)"
    workbook.close()
    report = (tmp_path / "log.provider_usage.csv").read_text(encoding="utf-8")
    assert "unbekannt" in report


def test_provider_usage_skips_without_credentials(monkeypatch, tmp_path):
    """Ohne API-Zugang wird der Schritt uebersprungen und es bleibt kein Netzaufruf."""
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_hints=True)
    monkeypatch.delenv("PROVIDER_MANAGEMENT_API_URL", raising=False)
    monkeypatch.delenv("PROVIDER_MANAGEMENT_API_TOKEN", raising=False)
    state = {"calls": []}
    monkeypatch.setattr(requests.sessions.Session, "request", _tutor_transport(state))
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "LOG_FILE": tmp_path / "log.csv",
    })
    # Die Lesung der Zugangsdaten wird neutralisiert (echte code/.env bleibt aussen vor).
    namespace["_provider_env_value"] = lambda key: ("", None)
    before = len(state["calls"])
    result = namespace["transfer_provider_usage"](log_file=tmp_path / "log.csv", transfer=False)
    assert result is None
    assert len(state["calls"]) == before


def test_provider_usage_reports_auth_errors(monkeypatch, tmp_path):
    """HTTP 401/403 der Management-API bleiben explizite Fehler, keine gute Bewertung."""
    source = tmp_path / "arbogen.xlsx"
    _build_workbook(source, with_hints=True)
    stamp = datetime.now(timezone.utc)
    state = {"calls": []}
    fallback = _tutor_transport(state)

    def transport(self, method, url, **kwargs):
        if (method or "").upper() == "GET" and url.endswith("/manage/logs"):
            return _FakeResponse(401, {"error": "Unauthorized"})
        return fallback(self, method, url, **kwargs)

    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_URL", "https://provider.example/v1")
    monkeypatch.setenv("PROVIDER_MANAGEMENT_API_TOKEN", "provider-secret")
    monkeypatch.setattr(requests.sessions.Session, "request", transport)
    namespace, _document = _execute(monkeypatch, overrides={
        "MODE": "live",
        "EXECUTE_LIVE": True,
        "EXCEL_FILE": source,
        "LOG_FILE": tmp_path / "log.csv",
    })
    with pytest.raises(RuntimeError, match="401"):
        namespace["transfer_provider_usage"](log_file=tmp_path / "log.csv", transfer=False)
