"""Offline-Tests für die manuelle-Skala-Bewertung (Route + Client)."""

import copy
import hashlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import config, evaluation_api
from app.hint_policy import HintPolicy
from evaluation import manual_judge
from evaluation.manual_judge import (
    MANUAL_JUDGE_RULE_ID,
    ManualJudgeError,
    build_manual_judge_payload,
    ensure_llm_columns,
    read_manual_targets,
    read_stack_status,
    run_manual_judge,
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
    monkeypatch.setattr(config, "EVALUATION_API_TOKEN", "private-evaluation-token")
    monkeypatch.setattr(config, "EVALUATION_JUDGE_MODEL", "judge-alias")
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
    monkeypatch.setattr(evaluation_api, "create_llm_client", lambda: llm)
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
    monkeypatch.setattr(config, "EVALUATION_API_TOKEN", "private-evaluation-token")
    monkeypatch.setattr(config, "EVALUATION_JUDGE_MODEL", "judge-alias")
    monkeypatch.setattr(config, "ALLOWED_MODELS", {"judge-alias"})
    monkeypatch.setattr(config, "DATABASE_PATH", Path("/tmp/opencode/never.db"))
    app = FastAPI()
    app.include_router(evaluation_api.router)
    client = TestClient(app)
    assert client.post("/api/evaluation/manual-judge", json={}).status_code == 404

    monkeypatch.setattr(config, "EVALUATION_API_ENABLED", True)
    assert client.post("/api/evaluation/manual-judge", json={}, headers={"X-Evaluation-Token": "falsch"}).status_code == 401

    payload = _workbook_payload()
    monkeypatch.setattr(config, "EVALUATION_JUDGE_MODEL", "")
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
            ["Aufgabe f(x)", "Studierenden Antwort Moodle", "Kontext", "LLM Systempromt"], start=1,
        ):
            sheet.cell(row=1, column=column, value=header)
        sheet.cell(row=2, column=1, value="Gegeben ist die Funktion f(x)=cos(x^2+1). Differenzieren Sie f einmal nach x.")
        sheet.cell(row=2, column=2, value=answer)
        sheet.cell(row=2, column=3, value=flags)
        sheet.cell(row=2, column=4, value="SYSTEM")
        for column, header in enumerate(["Hilfestufe", None, "LLM Tutor Antwort", "Bewertung (0-5)", "Grund"], start=1):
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
    assert workbook["R01"].cell(row=6, column=6).value == "LLM Bewertung"
    assert workbook["R01"].cell(row=6, column=7).value == "LLM Begründung"
    assert ensure_llm_columns(workbook) == []

    workbook["R02"].cell(row=6, column=6, value="Fremdinhalt")
    with pytest.raises(ManualJudgeError, match="unerwartete Inhalte"):
        ensure_llm_columns(workbook)


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_offline_run_adds_columns_without_network(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    before = workbook_path.read_bytes()

    def forbid_network(method, url, payload, timeout):
        pytest.fail("Offline-Modus darf keine Anfrage senden")

    monkeypatch.delenv("TUTOR_EVALUATION_TOKEN", raising=False)
    result = run_manual_judge(
        workbook_path=workbook_path,
        task_path=COS_TASK,
        execute_live=False,
        transport=forbid_network,
    )
    assert result["mode"] == "offline"
    assert result["targets_total"] == 4
    assert result["targets_pending"] == 4
    assert result["columns_added"] == ["R01", "R02"]
    workbook = openpyxl.load_workbook(workbook_path)
    assert workbook["R01"].cell(row=6, column=6).value == "LLM Bewertung"
    assert workbook["R01"].cell(row=7, column=6).value is None
    workbook.close()
    assert workbook_path.read_bytes() != before


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_writes_ratings_and_protects_filled_cells(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("TUTOR_EVALUATION_TOKEN", "private-test-token")
    posts = []

    def transport(method, url, payload, timeout):
        if method == "GET" and url.endswith("/api/evaluation/config"):
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "judge_model": "judge-alias",
                "configuration": {"hint_policy": {str(level): HintPolicy().get(level) for level in range(5)}},
            }, None, ""
        if method == "POST" and url.endswith("/api/evaluation/manual-judge"):
            posts.append(payload)
            bewertung = 5 if payload["expected_correctness"] == "correct" else 0
            return 200, {
                "manual_judgement": {
                    "bewertung": bewertung,
                    "begruendung": "Begruendung-" + payload["review_id"],
                },
                "judge_model": "judge-alias",
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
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
    assert workbook["R01"].cell(row=7, column=6).value == 5
    assert workbook["R01"].cell(row=7, column=7).value.startswith("Begruendung-R01-L0")
    assert workbook["R02"].cell(row=8, column=6).value == 0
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

    log_lines = Path(result["log_path"]).read_text(encoding="utf-8").splitlines()
    assert len(log_lines) == 5
    record = json.loads(log_lines[0])
    assert record["outcome"] == "written"
    assert record["hint_sha256"] == record["hint_sha256"]


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_skips_review_ids_and_writes_rest(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("TUTOR_EVALUATION_TOKEN", "private-test-token")

    def transport(method, url, payload, timeout):
        if method == "GET":
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "configuration": {"hint_policy": {str(level): HintPolicy().get(level) for level in range(5)}},
            }, None, ""
        return 200, {
            "manual_judgement": {"bewertung": 4, "begruendung": "ok-" + payload["review_id"]},
            "judge_model": "judge-alias", "config_sha256": "abc",
            "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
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
    assert workbook["R01"].cell(row=7, column=6).value is None
    assert workbook["R02"].cell(row=8, column=6).value is None
    assert workbook["R01"].cell(row=8, column=6).value == 4
    assert workbook["R02"].cell(row=7, column=6).value == 4
    workbook.close()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_aborts_on_rate_limit(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.setenv("TUTOR_EVALUATION_TOKEN", "private-test-token")
    calls = {"post": 0}

    def transport(method, url, payload, timeout):
        if method == "GET":
            return 200, {
                "config_sha256": "abc",
                "manual_judge_rule_id": MANUAL_JUDGE_RULE_ID,
                "configuration": {"hint_policy": {str(level): HintPolicy().get(level) for level in range(5)}},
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
    assert workbook["R01"].cell(row=7, column=6).value is None
    workbook.close()


@pytest.mark.skipif(openpyxl is None, reason="openpyxl nicht installiert")
def test_live_run_requires_token_for_config(monkeypatch, tmp_path):
    workbook_path = tmp_path / "arbogen.xlsx"
    _build_fixture_workbook(workbook_path)
    monkeypatch.delenv("TUTOR_EVALUATION_TOKEN", raising=False)
    with pytest.raises(ManualJudgeError, match="TUTOR_EVALUATION_TOKEN"):
        run_manual_judge(
            workbook_path=workbook_path,
            task_path=COS_TASK,
            execute_live=True,
            transport=manual_judge._default_transport,
            make_backup=False,
        )
