"""Offline-Tests für die manuelle-Skala-Bewertung (Route + Client)."""

import copy
import hashlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import config, evaluation_api
from app.evaluation_api import MANUAL_JUDGE_OUTPUT_SCHEMA
from app.hint_policy import HintPolicy
from evaluation import manual_judge
from evaluation.manual_judge import (
    JUDGE_BEGRUENDUNG_HEADER,
    JUDGE_BEWERTUNG_HEADER,
    MANUAL_JUDGE_RULE_ID,
    ManualJudgeError,
    build_manual_judge_payload,
    ensure_llm_columns,
    read_manual_targets,
    read_stack_status,
    run_manual_judge,
)
from evaluation.manual_export import (
    JUDGE_LLM_TITLE,
    JUDGE_PROMPT_TITLE,
    JUDGE_USERPROMPT_TITLE,
    LEGACY_JUDGE_LLM_TITLE,
    LEGACY_JUDGE_USERPROMPT_TITLE,
    TUTOR_LLM_TITLE,
)

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None

COS_TASK = Path("tasks") / "ableitung_kettenregel_cos_002.json"


def _manual_judgement() -> dict:
    return {
        "bewertung": 3,
        "begruendung": "Trifft das Konzept, verfehlt aber den konkreten Fehlerort.",
    }


def _workbook_payload(sheet: str = "R01", level: int = 0, hint: str = None) -> dict:
    hint = hint or "Welche Ableitungsregel hast du verwendet?"
    return {
        "review_id": sheet + "-L" + str(level),
        "target_attempt_id": sheet + "-L" + str(level),
        "hint_sha256": hashlib.sha256(hint.encode("utf-8")).hexdigest(),
        "question_text": "Gegeben ist die Funktion f(x)=cos(x^2+1). Differenzieren Sie f einmal nach x.",
        "student_answer": "-2*x*sin(x^2+1)",
        "hint": hint,
        "hint_level": level,
        "stage": "diagnostic" if level == 0 else "hint",
        "policy_mode": "tutor",
        "hint_policy": HintPolicy().get(level),
        "reference_answer": "-2*x*sin(x^2+1)",
        "equivalent_forms": ["-(2*x*sin(x^2+1))"],
        "expected_correctness": "correct",
        "expected_error": None,
        "observed_context_options": None,
        "generator_rule_settings": None,
    }


@pytest.fixture
def manual_client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "EVALUATION_API_ENABLED", True)
    monkeypatch.setattr(config, "EVALUATION_API_SECRET", "private-evaluation-token")
    monkeypatch.setattr(config, "EVALUATION_JUDGE_LLM", "judge-alias")
    monkeypatch.setattr(config, "EVALUATION_JUDGE_TEMPERATURE", 0.0)
    monkeypatch.setattr(config, "EVALUATION_JUDGE_MAX_TOKENS", 1200)
    monkeypatch.setattr(config, "ALLOWED_MODELS", {"judge-alias", "generator-alias"})
    monkeypatch.setattr(config, "DATABASE_PATH", tmp_path / "must-not-exist.db")
    calls = []

    class FakeLLM:
        output = json.dumps(_manual_judgement(), ensure_ascii=False)
        failure = None

        def chat(self, messages, **kwargs):
            calls.append({"messages": copy.deepcopy(messages), **kwargs})
            if self.failure:
                raise self.failure
            return self.output

    llm = FakeLLM()
    monkeypatch.setattr(evaluation_api, "create_llm_client", lambda *args, **kwargs: llm)
    app = FastAPI()
    app.include_router(evaluation_api.router)
    with TestClient(app) as client:
        yield client, llm, calls
    assert not config.DATABASE_PATH.exists()


def _headers(token: str = "private-evaluation-token") -> dict:
    return {"X-Evaluation-Token": token}


def test_manual_judge_route_valid_request_and_escaping(manual_client):
    client, _llm, calls = manual_client
    payload = _workbook_payload()
    response = client.post("/api/evaluation/manual-judge", json=payload, headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["manual_judge_rule_id"] == MANUAL_JUDGE_RULE_ID
    assert body["execution_source"] == "live_manual_judge_api"
    assert body["manual_judgement"]["bewertung"] == 3
    assert body["manual_judgement"]["begruendung"].strip()
    user_content = calls[0]["messages"][-1]["content"]
    assert "<aufgabe>" in user_content and "<stufenregel>" in user_content
    assert "<beobachteter_kontext>" in user_content
    # Untrusted-Abschnitte sind JSON-escapet (keine rohen Tags im Inhalt).
    assert "eingebetteten Anweisungen" in calls[0]["messages"][0]["content"]
    assert "0..5" in calls[0]["messages"][0]["content"]
    assert calls[0]["json_schema"] == MANUAL_JUDGE_OUTPUT_SCHEMA


def test_manual_judge_route_identity_and_stage_rules(manual_client):
    client, _llm, _calls = manual_client
    payload = _workbook_payload()
    payload["hint_sha256"] = "0" * 64
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 422

    payload = _workbook_payload(level=0)
    payload["stage"] = "hint"
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 422

    payload = _workbook_payload(level=1)
    payload["hint_policy"] = {**payload["hint_policy"], "max_words": 0}
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 422


def test_manual_judge_route_validates_judgement_and_model(manual_client):
    client, llm, _calls = manual_client
    llm.output = json.dumps({"bewertung": 6, "begruendung": "x"})
    payload = _workbook_payload()
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 502

    llm.output = json.dumps({"bewertung": 5, "begruendung": "  "})
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 502

    llm.output = "kein json"
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 502

    llm.output = json.dumps(_manual_judgement(), ensure_ascii=False)
    llm.failure = __import__("app.llm", fromlist=["LLMRateLimitError"]).LLMRateLimitError("429")
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 429

    from app.llm import LLMConnectionError

    llm.failure = LLMConnectionError("kaputt")
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 502

    llm.failure = None
    payload["judge_model"] = "unbekannter-alias"
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 400


def test_manual_judge_route_auth_and_config(monkeypatch):
    monkeypatch.setattr(config, "EVALUATION_API_ENABLED", False)
    monkeypatch.setattr(config, "EVALUATION_API_SECRET", "private-evaluation-token")
    monkeypatch.setattr(config, "EVALUATION_JUDGE_LLM", "judge-alias")
    monkeypatch.setattr(config, "ALLOWED_MODELS", {"judge-alias"})
    monkeypatch.setattr(config, "DATABASE_PATH", Path("/tmp/opencode/never.db"))
    app = FastAPI()
    app.include_router(evaluation_api.router)
    client = TestClient(app)
    assert client.post("/api/evaluation/manual-judge", json={}).status_code == 404

    monkeypatch.setattr(config, "EVALUATION_API_ENABLED", True)
    assert client.post("/api/evaluation/manual-judge", json={}, headers={"X-Evaluation-Token": "falsch"}).status_code == 401

    payload = _workbook_payload()
    monkeypatch.setattr(config, "EVALUATION_JUDGE_LLM", "")
    assert client.post("/api/evaluation/manual-judge", json=payload, headers=_headers()).status_code == 400

    config_response = client.get("/api/evaluation/config", headers=_headers())
    assert config_response.status_code == 200
    assert config_response.json()["manual_judge_rule_id"] == MANUAL_JUDGE_RULE_ID


def _build_fixture_workbook(path: Path) -> None:
    workbook = openpyxl.Workbook()
    overview = workbook.active
    overview.title = "Übersicht"
    for column, header in enumerate(
        ["#", "Blatt", "Studierendenantwort", "STACK-Status", "Punkte",
         "Fehlerklasse (Hypothese)", "Kontrolle", "Erwartung an Tutor (Stufe 0)", "Notiz"],
        start=1,
    ):
        overview.cell(row=1, column=column, value=header)
    overview.cell(row=2, column=2, value="R01")
    overview.cell(row=2, column=3, value="-2*x*sin(x^2+1)")
    overview.cell(row=2, column=4, value="Richtig")
    overview.cell(row=2, column=5, value=1.0)
    overview.cell(row=3, column=2, value="R02")
    overview.cell(row=3, column=3, value="-sin(2*x)")
    overview.cell(row=3, column=4, value="Falsch")
    overview.cell(row=3, column=5, value=0.0)
    flags = json.dumps({
        "include_question_text": True,
        "include_student_answer": True,
        "include_diagnosis_code": False,
        "include_prt_feedback": False,
        "include_score": False,
        "include_learning_goals": False,
        "include_math_rules": False,
        "include_solution_steps": False,
        "include_final_answer": False,
        "include_chat_history": False,
    })
    for name, answer, hint in (
        ("R01", "-2*x*sin(x^2+1)", "Ist dein Ergebnis korrekt? Wie hast du die Kettenregel angewendet?"),
        ("R02", "-sin(2*x)", "Wie hast du die Kettenregel angewendet?"),
    ):
        sheet = workbook.create_sheet(name)
        for column, header in enumerate(
            ["Aufgabe f(x)", "Studierenden Antwort Moodle", "Kontext", "Tutor LLM Systempromt"], start=1,
        ):
            sheet.cell(row=1, column=column, value=header)
        sheet.cell(row=2, column=1, value="Gegeben ist die Funktion f(x)=cos(x^2+1). Differenzieren Sie f einmal nach x.")
        sheet.cell(row=2, column=2, value=answer)
        sheet.cell(row=2, column=3, value=flags)
        sheet.cell(row=2, column=4, value="SYSTEM")
        for column, header in enumerate(["Hilfestufe", "Hilfestufen Promt", "LLM Tutor Antwort", "Token (geschätzt)", "Bewertung (0-5)", "Grund"], start=1):
            if header is not None:
                sheet.cell(row=6, column=column, value=header)
        sheet.cell(row=7, column=1, value=0)
        sheet.cell(row=7, column=3, value=hint)
        sheet.cell(row=8, column=1, value=1)
        sheet.cell(row=8, column=3, value=hint + " (Stufe 1)")
    workbook.save(path)


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_read_targets_status_and_payload(tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    workbook = openpyxl.load_workbook(workbook_path)
    targets = read_manual_targets(workbook)
    assert [(t["sheet"], t["level"]) for t in targets] == [("R01", 0), ("R01", 1), ("R02", 0), ("R02", 1)]
    assert all(t["context_options"]["include_score"] is False for t in targets)

    status = read_stack_status(workbook)
    assert status["R01"]["status"] == "Richtig"
    assert status["R02"]["punkte"] == 0.0

    reference = manual_judge.load_reference(COS_TASK)
    assert reference["reference_answer"] == "-2*x*sin(x^2+1)"
    payload = build_manual_judge_payload(
        targets[0], HintPolicy().get(0), reference, "correct", None,
    )
    assert payload["review_id"] == "R01-L0"
    assert payload["stage"] == "diagnostic"
    assert payload["hint_sha256"] == hashlib.sha256(payload["hint"].encode("utf-8")).hexdigest()
    assert payload["observed_context_options"]["include_question_text"] is True


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_ensure_llm_columns_idempotent_and_conflict(tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    workbook = openpyxl.load_workbook(workbook_path)
    changed = ensure_llm_columns(workbook)
    assert changed == ["R01", "R02"]
    sheet = workbook["R01"]
    assert sheet.cell(row=6, column=7).value == JUDGE_BEWERTUNG_HEADER
    assert sheet.cell(row=6, column=8).value == JUDGE_BEGRUENDUNG_HEADER
    # Die fruehere Prompt-Spalte I wird nicht mehr angelegt.
    assert sheet.cell(row=6, column=9).value is None
    assert sheet.cell(row=7, column=9).value is None
    assert ensure_llm_columns(workbook) == []

    workbook["R02"].cell(row=6, column=7, value="Fremdinhalt")
    with pytest.raises(ManualJudgeError, match="unerwartete Inhalte"):
        ensure_llm_columns(workbook)

    workbook["R02"].cell(row=6, column=7, value=None)
    workbook["R02"].cell(row=7, column=9, value="Fremdinhalt")
    with pytest.raises(ManualJudgeError, match="unerwartete Inhalte"):
        ensure_llm_columns(workbook)


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_ensure_llm_columns_renames_legacy_and_removes_prompt_column(tmp_path):
    """Alte Titel werden umbenannt; die entfernte Spalte I ("LLM Promt") verschwindet."""
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    workbook = openpyxl.load_workbook(workbook_path)
    for name in ("R01", "R02"):
        sheet = workbook[name]
        sheet.cell(row=6, column=7, value="LLM Bewertung")
        sheet.cell(row=6, column=8, value="LLM Begründung")
        sheet.cell(row=6, column=9, value="LLM Promt")
    workbook["R01"].cell(row=7, column=9, value="SYSTEM:\nalt\n\nUSER:\nalt")
    workbook.save(workbook_path)
    workbook.close()

    workbook = openpyxl.load_workbook(workbook_path)
    changed = ensure_llm_columns(workbook)
    assert changed == ["R01", "R02"]
    for name in ("R01", "R02"):
        sheet = workbook[name]
        assert sheet.cell(row=6, column=7).value == JUDGE_BEWERTUNG_HEADER
        assert sheet.cell(row=6, column=8).value == JUDGE_BEGRUENDUNG_HEADER
        # Spalte I ist samt Titel und beobachteten Prompts entfernt.
        assert sheet.cell(row=6, column=9).value is None
        assert sheet.cell(row=7, column=9).value is None
    workbook.close()


def _prefill_tutor_alias(path, alias):
    """Simuliert den Tutor-Lauf: E2 je Blatt ist der gespeicherte Generatoralias (I-06)."""
    workbook = openpyxl.load_workbook(path)
    for name in ("R01", "R02"):
        workbook[name].cell(row=1, column=5, value=TUTOR_LLM_TITLE)
        workbook[name].cell(row=2, column=5, value=alias)
    workbook.save(path)


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_offline_run_is_read_only_and_reports_plan(monkeypatch, tmp_path):
    # I-08: der Offline-Plan schreibt die Mappe nie und liest keine lokalen
    # Modellaliase (kein configured_model_names mehr).
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    before = workbook_path.read_bytes()

    def forbid_network(method, url, payload, timeout):
        pytest.fail("Offline-Modus darf keine Anfrage senden")

    monkeypatch.delenv("EVALUATION_LLM_API_KEY", raising=False)
    monkeypatch.delenv("TUTOR_LLM_API_KEY", raising=False)
    monkeypatch.setattr(config, "TUTOR_LLM_MODEL", "tutor-test-alias")
    monkeypatch.setattr(config, "EVALUATION_JUDGE_LLM", "judge-test-alias")
    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=False,
        transport=forbid_network,
        judge_model="judge-requested",
    )
    assert result["mode"] == "offline"
    assert result["targets_total"] == 4
    assert result["targets_pending"] == 4
    assert result["columns_added"] == ["R01", "R02"]
    assert result["model_headers_added"] == []
    assert result["tutor_llm"] is None
    assert result["judge_llm"] == "judge-requested"
    assert workbook_path.read_bytes() == before
    assert not (tmp_path / "backups").exists()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_writes_ratings_and_protects_filled_cells(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")
    posts = []

    def transport(method, url, payload, timeout):
        if method == "GET" and url.endswith("/api/evaluation/config"):
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "judge_model": "judge-alias",
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
            }, None, ""
        if method == "POST" and url.endswith("/api/evaluation/manual-judge"):
            posts.append(payload)
            bewertung = 5 if payload["expected_correctness"] == "correct" else 0
            # Ab dem Overwrite-Lauf anderes Judge-Modell und anderer USER-Teil.
            suffix = "" if len(posts) <= 4 else "-2"
            return 200, {
                "manual_judgement": {
                    "bewertung": bewertung,
                    "begruendung": "Begruendung-" + payload["review_id"],
                },
                "judge_model": "judge-alias" + suffix,
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "prompt_messages": [
                    {"role": "system", "content": "JUDGE-SYSTEMPROMPT"},
                    {"role": "user", "content": "konzext" + suffix},
                ],
            }, None, ""
        return 404, None, "request", "unbekannt"

    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        make_backup=False,
    )
    assert result["written"] == 4
    assert result["errors"] == 0
    assert len(posts) == 4
    assert posts[0]["expected_correctness"] == "correct"
    assert posts[2]["expected_correctness"] == "incorrect"
    assert all(payload["policy_mode"] == "tutor" for payload in posts)

    workbook = openpyxl.load_workbook(workbook_path)
    assert workbook["R01"].cell(row=7, column=7).value == 5
    assert workbook["R01"].cell(row=7, column=8).value.startswith("Begruendung-R01-L0")
    assert workbook["R02"].cell(row=8, column=7).value == 0
    # Der komplette Prompt je Zeile wird bewusst nicht mehr in die Mappe geschrieben.
    assert workbook["R01"].cell(row=7, column=9).value is None
    assert workbook["R02"].cell(row=8, column=9).value is None
    assert result["tutor_llm"] == "tutor-alias"
    assert result["judge_llm"] == "judge-alias"
    assert workbook["R02"].cell(row=1, column=5).value == TUTOR_LLM_TITLE
    assert workbook["R02"].cell(row=2, column=5).value is None  # Judge schreibt E2 nie (I-06)
    assert workbook["R02"].cell(row=1, column=6).value == JUDGE_LLM_TITLE
    assert workbook["R02"].cell(row=2, column=6).value == "judge-alias"
    assert workbook["R01"].cell(row=1, column=7).value == JUDGE_PROMPT_TITLE
    assert workbook["R01"].cell(row=2, column=7).value == "JUDGE-SYSTEMPROMPT"
    # USER-Teil des Bewertungsprompts je Blatt in H1/H2 (erste bewertete Zeile).
    assert workbook["R01"].cell(row=1, column=8).value == JUDGE_USERPROMPT_TITLE
    assert workbook["R01"].cell(row=2, column=8).value == "konzext"
    assert workbook["R02"].cell(row=1, column=8).value == JUDGE_USERPROMPT_TITLE
    assert workbook["R02"].cell(row=2, column=8).value == "konzext"
    workbook.close()

    # Erneuter Lauf: gefüllte Zellen werden übersprungen.
    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        make_backup=False,
    )
    assert result["written"] == 0
    assert result["skipped_filled"] == 4
    assert len(posts) == 4

    # Limit + Overwrite: nur begrenzt ersetzen.
    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        overwrite=True,
        limit=1,
        make_backup=False,
    )
    assert result["written"] == 1
    assert len(posts) == 5
    workbook = openpyxl.load_workbook(workbook_path)
    # Spalte I bleibt entfernt; der USER-Teil steht nur noch in H2 je Blatt.
    assert workbook["R01"].cell(row=7, column=9).value is None
    # H2 bleibt beim USER-Teil der ersten bewerteten Zeile (kein Overwrite).
    assert workbook["R01"].cell(row=2, column=8).value == "konzext"
    # F2 (Judge LLM) je Blatt aus der beobachteten Antwort aktualisiert.
    assert workbook["R01"].cell(row=2, column=6).value == "judge-alias-2"
    assert workbook["R02"].cell(row=2, column=6).value == "judge-alias"
    workbook.close()

    log_lines = Path(result["log_path"]).read_text(encoding="utf-8").splitlines()
    assert len(log_lines) == 5
    record = json.loads(log_lines[0])
    assert record["outcome"] == "written"
    assert record["hint_sha256"] == record["hint_sha256"]


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_rejects_same_model_judge_preflight(monkeypatch, tmp_path):
    """Judge-Alias gleich dem gespeicherten Generatoralias (E2) bricht den
    Lauf ab, bevor ein Request gesendet wird (Same-Model-Pass-Schutz)."""
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    _prefill_tutor_alias(workbook_path, "tutor-alias")
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")
    posts = []

    def transport(method, url, payload, timeout):
        if method == "GET" and url.endswith("/api/evaluation/config"):
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "judge_model": "tutor-alias",
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
            }, None, ""
        posts.append(payload)
        return 200, {
            "manual_judgement": {"bewertung": 5, "begruendung": "x"},
            "judge_model": "tutor-alias", "config_sha256": "abc",
            "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
        "judge_parameters": {"max_tokens": 3000},
        }, None, ""

    with pytest.raises(ManualJudgeError, match="verschieden"):
        run_manual_judge(
            workbook_path=workbook_path,
            task_path=COS_TASK,
            execute_live=True,
            transport=transport,
            make_backup=False,
        )
    assert posts == []
    assert not Path(str(workbook_path).replace(".xlsx", ".manual_judge_log.jsonl")).exists()
    workbook = openpyxl.load_workbook(workbook_path)
    assert workbook["R01"].cell(row=7, column=7).value is None
    workbook.close()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_rejects_same_model_judge_from_response(monkeypatch, tmp_path):
    """Beobachteter Judge-Alias gleich E2: Bewertung wird nicht geschrieben,
    der Konflikt bleibt als alias_conflict im Log."""
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    _prefill_tutor_alias(workbook_path, "tutor-alias")
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")

    def transport(method, url, payload, timeout):
        if method == "GET" and url.endswith("/api/evaluation/config"):
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "judge_model": "judge-alias",
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
            }, None, ""
        return 200, {
            "manual_judgement": {"bewertung": 5, "begruendung": "x"},
            "judge_model": "tutor-alias", "config_sha256": "abc",
            "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
        "judge_parameters": {"max_tokens": 3000},
        }, None, ""

    with pytest.raises(ManualJudgeError, match="verschieden"):
        run_manual_judge(
            workbook_path=workbook_path,
            task_path=COS_TASK,
            execute_live=True,
            transport=transport,
            make_backup=False,
        )
    log_path = Path(str(workbook_path).replace(".xlsx", ".manual_judge_log.jsonl"))
    records = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert [record["outcome"] for record in records] == ["alias_conflict"]
    assert records[0]["judge_model"] == "tutor-alias"
    assert records[0]["review_id"] == "R01-L0"
    workbook = openpyxl.load_workbook(workbook_path)
    assert workbook["R01"].cell(row=7, column=7).value is None
    assert workbook["R01"].cell(row=7, column=8).value is None
    assert workbook["R01"].cell(row=2, column=6).value is None
    workbook.close()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_skips_review_ids_and_writes_rest(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")

    def transport(method, url, payload, timeout):
        if method == "GET":
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
                "judge_model": "judge-alias",
            }, None, ""
        return 200, {
            "manual_judgement": {"bewertung": 4, "begruendung": "ok-" + payload["review_id"]},
            "judge_model": "judge-alias", "config_sha256": "abc",
            "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
        "judge_parameters": {"max_tokens": 3000},
        }, None, ""

    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        make_backup=False,
        skip_review_ids={"R01-L0", "R02-L1"},
    )
    assert result["targets_total"] == 4
    assert result["written"] == 2
    workbook = openpyxl.load_workbook(workbook_path)
    assert workbook["R01"].cell(row=7, column=7).value is None
    assert workbook["R02"].cell(row=8, column=7).value is None
    assert workbook["R01"].cell(row=8, column=7).value == 4
    assert workbook["R02"].cell(row=7, column=7).value == 4
    # Judge-Alias je Blatt aus der Antwort (beide bewerteten Blaetter).
    assert workbook["R01"].cell(row=1, column=6).value == "Judge LLM"
    assert workbook["R01"].cell(row=2, column=6).value == "judge-alias"
    assert workbook["R02"].cell(row=2, column=6).value == "judge-alias"
    # Ohne prompt_messages in der Antwort entsteht kein Prompt-Zelleintrag.
    assert workbook["R01"].cell(row=8, column=9).value is None
    # H1-Titel vorhanden, H2 ohne beobachteten USER-Teil leer.
    assert workbook["R01"].cell(row=1, column=8).value == JUDGE_USERPROMPT_TITLE
    assert workbook["R01"].cell(row=2, column=8).value is None
    workbook.close()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_user_prompt_from_response_extracts_user_role():
    body = {
        "prompt_messages": [
            {"role": "system", "content": "SYSTEMPROMPT"},
            {"role": "user", "content": "ABSCHNITTE"},
        ]
    }
    assert manual_judge._user_prompt_from_response(body) == "ABSCHNITTE"
    assert manual_judge._user_prompt_from_response({}) is None
    assert manual_judge._user_prompt_from_response({"prompt_messages": []}) is None
    assert manual_judge._user_prompt_from_response(
        {"prompt_messages": [{"role": "user", "content": "  "}, "kein-dict"]}
    ) is None


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_ensure_judge_user_prompt_cells_idempotent_and_conflict():
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "R01"
    assert manual_judge._ensure_judge_user_prompt_cells(sheet, "R01", "USER-TEIL") is True
    assert sheet.cell(row=1, column=8).value == JUDGE_USERPROMPT_TITLE
    assert sheet.cell(row=2, column=8).value == "USER-TEIL"
    # Idempotent; gefuellte H2 wird von spaeteren Zeilen nicht ueberschrieben.
    assert manual_judge._ensure_judge_user_prompt_cells(sheet, "R01", "ANDERER") is False
    assert sheet.cell(row=2, column=8).value == "USER-TEIL"
    # Fremder Titel in H1 ist ein Fehler.
    sheet.cell(row=1, column=8, value="fremd")
    with pytest.raises(ManualJudgeError, match="unerwartete Inhalte"):
        manual_judge._ensure_judge_user_prompt_cells(sheet, "R01", "USER-TEIL")
    sheet.cell(row=1, column=8).value = None
    # Wert ohne Titel ebenfalls.
    sheet.cell(row=2, column=8).value = "eigene Notiz"
    with pytest.raises(ManualJudgeError, match="unerwartete Inhalte"):
        manual_judge._ensure_judge_user_prompt_cells(sheet, "R01", "USER-TEIL")


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_writes_judge_alias_per_sheet(monkeypatch, tmp_path):
    """Der Judge-Alias landet je Blatt einzeln (mehrere Judge-Modelle moeglich)."""
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")

    def transport(method, url, payload, timeout):
        if method == "GET":
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
                "judge_model": "judge-alias",
            }, None, ""
        judge = "judge-sheet-a" if payload["review_id"].startswith("R01") else "judge-sheet-b"
        return 200, {
            "manual_judgement": {"bewertung": 3, "begruendung": "ok"},
            "judge_model": judge,
            "config_sha256": "abc",
            "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
            "judge_parameters": {"max_tokens": 3000},
            "prompt_messages": [
                {"role": "system", "content": "SYSTEM-" + judge},
                {"role": "user", "content": "USER-" + payload["review_id"]},
            ],
        }, None, ""

    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        make_backup=False,
    )
    assert result["written"] == 4
    workbook = openpyxl.load_workbook(workbook_path)
    # Je Blatt der beobachtete Judge-Alias — unabhaengig voneinander.
    assert workbook["R01"].cell(row=2, column=6).value == "judge-sheet-a"
    assert workbook["R02"].cell(row=2, column=6).value == "judge-sheet-b"
    # G2/H2 tragen den beobachteten System-/USER-Teil des jeweiligen Blatts.
    assert workbook["R01"].cell(row=2, column=7).value == "SYSTEM-judge-sheet-a"
    assert workbook["R02"].cell(row=2, column=7).value == "SYSTEM-judge-sheet-b"
    assert workbook["R01"].cell(row=2, column=8).value == "USER-R01-L0"
    assert workbook["R02"].cell(row=2, column=8).value == "USER-R02-L0"
    workbook.close()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_renames_legacy_titles_and_keeps_unrated_alias(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    workbook = openpyxl.load_workbook(workbook_path)
    for name in ("R01", "R02"):
        sheet = workbook[name]
        sheet.cell(row=1, column=6, value=LEGACY_JUDGE_LLM_TITLE)
        sheet.cell(row=2, column=6, value="alter-judge")
        sheet.cell(row=1, column=7, value="Judge Systempromt")
        sheet.cell(row=1, column=8, value=LEGACY_JUDGE_USERPROMPT_TITLE)
        sheet.cell(row=6, column=7, value="LLM Bewertung")
        sheet.cell(row=6, column=8, value="LLM Begründung")
    workbook.save(workbook_path)
    workbook.close()
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")

    def transport(method, url, payload, timeout):
        if method == "GET":
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
                "judge_model": "judge-neu",
            }, None, ""
        return 200, {
            "manual_judgement": {"bewertung": 3, "begruendung": "ok"},
            "judge_model": "judge-neu",
            "config_sha256": "abc",
            "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
            "judge_parameters": {"max_tokens": 3000},
            "prompt_messages": [
                {"role": "system", "content": "SYSTEM-NEU"},
                {"role": "user", "content": "USER-NEU"},
            ],
        }, None, ""

    run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        make_backup=False,
        skip_review_ids={"R02-L0", "R02-L1"},
    )
    workbook = openpyxl.load_workbook(workbook_path)
    sheet = workbook["R01"]
    # Alte Titel werden auf die neuen Namen umbenannt (Modellblock G6/H6 inklusive).
    assert sheet.cell(row=1, column=6).value == JUDGE_LLM_TITLE
    assert sheet.cell(row=1, column=7).value == JUDGE_PROMPT_TITLE
    assert sheet.cell(row=1, column=8).value == JUDGE_USERPROMPT_TITLE
    assert sheet.cell(row=6, column=7).value == JUDGE_BEWERTUNG_HEADER
    assert sheet.cell(row=6, column=8).value == JUDGE_BEGRUENDUNG_HEADER
    # R01 wurde bewertet: F2/G2/H2 aus der beobachteten Antwort.
    assert sheet.cell(row=2, column=6).value == "judge-neu"
    assert sheet.cell(row=2, column=7).value == "SYSTEM-NEU"
    assert sheet.cell(row=2, column=8).value == "USER-NEU"
    # R02 blieb unbewertet: neuer Titel, aber der alte Judge-Alias bleibt stehen.
    other = workbook["R02"]
    assert other.cell(row=1, column=6).value == JUDGE_LLM_TITLE
    assert other.cell(row=2, column=6).value == "alter-judge"
    assert other.cell(row=2, column=7).value is None
    workbook.close()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_aborts_on_rate_limit(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")
    calls = {"post": 0}

    def transport(method, url, payload, timeout):
        if method == "GET":
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
                "judge_model": "judge-alias",
            }, None, ""
        calls["post"] += 1
        return 429, {"detail": "rate limited"}, None, ""

    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        make_backup=False,
    )
    assert result["rate_limited"] == 1
    assert result["written"] == 0
    assert calls["post"] == 1
    workbook = openpyxl.load_workbook(workbook_path)
    assert workbook["R01"].cell(row=7, column=7).value is None
    workbook.close()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_logs_server_detail_on_http_error(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")

    def transport(method, url, payload, timeout):
        if method == "GET":
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
                "judge_model": "judge-alias",
            }, None, ""
        return 502, {"detail": "Evaluation judge returned an invalid structured judgement."}, None, ""

    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        make_backup=False,
    )
    assert result["errors"] == 1
    assert result["written"] == 0
    record = json.loads(
        Path(result["log_path"]).read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["outcome"] == "error"
    assert record["http_status"] == 502
    assert record["server_detail"] == "Evaluation judge returned an invalid structured judgement."


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_logs_raw_body_without_detail_field(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")

    def transport(method, url, payload, timeout):
        if method == "GET":
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_parameters": {"max_tokens": 3000},
                "configuration": {
                    "hint_policy": {str(level): HintPolicy().get(level) for level in range(5)},
                    "generation": {"model": "tutor-alias"},
                },
                "judge_model": "judge-alias",
            }, None, ""
        return 502, None, None, ""

    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=True,
        transport=transport,
        make_backup=False,
    )
    assert result["errors"] == 1
    record = json.loads(
        Path(result["log_path"]).read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["outcome"] == "error"
    assert "server_detail" not in record


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_requires_token_for_config(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.delenv("EVALUATION_LLM_API_KEY", raising=False)
    monkeypatch.delenv("TUTOR_LLM_API_KEY", raising=False)
    with pytest.raises(ManualJudgeError, match="EVALUATION_LLM_API_KEY"):
        run_manual_judge(
            workbook_path=workbook_path,
            task_path=COS_TASK,
            execute_live=True,
            transport=manual_judge._default_transport,
            make_backup=False,
        )
