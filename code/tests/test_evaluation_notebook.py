"""Bibliotheksebene der Notebook-Unterstützung (evaluation/notebook.py).

Planung, Offline-Demo, lokale Vorschau, geschützter Config-Fetch und
Task-Snapshots — ohne Ausführung der Notebook-Zellen. Die interaktive
Testbench wurde im Rückbau A.7 entfernt (Funktionsverlust dokumentiert).
"""

import json
import shutil
from pathlib import Path

import pytest

from evaluation.checks import run_checks_for_run
from evaluation.corpus import configuration_sha256, load_cases, load_profiles, sha256_file
from evaluation.models import PROFILE_FLAG_NAMES
from evaluation.notebook import (
    fetch_server_configuration,
    load_expected_configuration,
    prepare_run,
    preview_messages,
    read_jsonl,
    verify_notebook_inputs,
    write_demo_results,
)
from evaluation.task_cases import task_source_hashes
from evaluation.report import build_report, export_review_packet
from evaluation.runner import CODE_DIR, Runner, RunnerError, load_plan

EVAL_DIR = CODE_DIR / "evaluation"


@pytest.fixture
def run_options(tmp_path):
    flags = {name: False for name in PROFILE_FLAG_NAMES}
    flags.update(include_question_text=True, include_student_answer=True)
    return {
        "run_dir": tmp_path / "demo-001",
        "corpus_path": EVAL_DIR / "data" / "example_cases.jsonl",
        "profiles_path": EVAL_DIR / "data" / "context_profiles.json",
        "case_ids": ["chain-exp-missing-inner-001", "prod-missing-term-002"],
        "profile_ids": ["base", "custom"],
        "custom_flags": flags,
        "hint_levels": [1, 3],
        "model": None,
        "mode": "demo",
        "base_url": "http://tutor.test",
    }


def test_plan_freezes_selected_inputs_and_rejects_changed_configuration(run_options):
    manifest = prepare_run(**run_options)
    run_dir = run_options["run_dir"]
    assert manifest["execution_mode"] == "offline_demo"
    assert manifest["counts"]["jobs"] == 8
    assert len(load_cases(CODE_DIR / manifest["paths"]["corpus"])) == 2
    assert len(load_profiles(CODE_DIR / manifest["paths"]["profiles"]).profiles) == 2
    assert prepare_run(**run_options) == manifest
    original_plan = (run_dir / "plan.jsonl").read_bytes()
    with pytest.raises(RunnerError, match="Konfiguration geaendert"):
        prepare_run(**{**run_options, "hint_levels": [4]})
    assert (run_dir / "plan.jsonl").read_bytes() == original_plan
    assert not (run_dir / "generations.jsonl").exists()


@pytest.mark.parametrize("changes", [
    {"mode": "invalid"},
    {"mode": "live", "model": None},
    {"case_ids": ["unknown-case"]},
    {"profile_ids": ["unknown-profile"]},
    {"profile_ids": []},
    {"hint_levels": []},
    {"allow_unverified_cases": False},
])
def test_invalid_selection_writes_no_run(run_options, changes):
    with pytest.raises(ValueError):
        prepare_run(**{**run_options, **changes})
    assert not run_options["run_dir"].exists()


def test_empty_case_filter_selects_all_and_history_is_rejected(run_options):
    manifest = prepare_run(**{**run_options, "case_ids": []})
    assert manifest["counts"]["cases"] == 12
    flags = {**run_options["custom_flags"], "include_chat_history": True}
    with pytest.raises(ValueError, match="Historie"):
        prepare_run(**{**run_options, "custom_flags": flags})


def test_demo_checks_are_visible_but_excluded_from_quality_reporting(
    run_options, monkeypatch,
):
    import requests

    def forbid_network(*args, **kwargs):
        pytest.fail("Offline demo must not make a network request")

    monkeypatch.setattr(requests.sessions.Session, "request", forbid_network)
    prepare_run(**run_options)
    run_dir = run_options["run_dir"]
    records = write_demo_results(run_dir)
    assert write_demo_results(run_dir) == records
    assert len(records) == 8
    assert all(record["execution_source"] == "offline_demo" for record in records)
    assert all(record["duration_ms"] is None for record in records)
    assert all(record["returned"]["model"] == "offline-demo-kein-llm" for record in records)
    run_checks_for_run(run_dir)
    assert any(
        check["check_id"] == "final_answer_disclosure" and check["status"] == "fail"
        for check in read_jsonl(run_dir / "checks.jsonl")
    )
    assert export_review_packet(run_dir)["packet_rows"] == 0
    report = build_report(run_dir)
    assert report["coverage"]["generations_total"] == 0
    assert report["coverage"]["checks_total"] == 0
    with pytest.raises(RunnerError, match="Demolauf"):
        Runner(run_dir).run(execute_live=True)


def test_preview_uses_the_real_double_guard(run_options):
    prepare_run(**{**run_options, "profile_ids": ["solution"], "hint_levels": [1, 3, 4]})
    for job in load_plan(run_options["run_dir"]):
        payload = job["request_payload"]
        assert payload["stack"]["final_answer"]
        messages = preview_messages(payload)
        user_content = messages[-1]["content"]
        assert ("MUSTERL\u00d6SUNG" in user_content) == (job["hint_level"] == 4)
        assert ("L\u00d6SUNGSSCHRITTE" in user_content) == (job["hint_level"] >= 3)


def test_demo_cannot_overwrite_live_run(run_options):
    prepare_run(**{**run_options, "mode": "live", "model": "test-model"})
    with pytest.raises(RunnerError, match="Demolauf"):
        write_demo_results(run_options["run_dir"])
    assert not (run_options["run_dir"] / "generations.jsonl").exists()


@pytest.fixture
def task_options(run_options, tmp_path):
    tasks_dir = tmp_path / "authored-tasks"
    tasks_dir.mkdir()
    for source in (CODE_DIR / "tasks").glob("*.json"):
        (tasks_dir / source.name).write_bytes(source.read_bytes())
    schema_path = tmp_path / "task-schema.json"
    schema_path.write_bytes((CODE_DIR / "schemas" / "stack_ai_tutor_task.schema.json").read_bytes())
    return {
        **run_options, "corpus_path": None, "tasks_dir": tasks_dir, "task_schema_path": schema_path,
        "case_ids": ["task-chain-exp-missing-inner-001", "task-prod-missing-term-001"],
        "hint_levels": [0, 1], "allow_task_derived_cases": True,
    }


def public_snapshot(**rules):
    policy = json.loads((CODE_DIR / "config" / "hint_levels.json").read_text(encoding="utf-8"))
    flags = {name: name in {"include_question_text", "include_student_answer"} for name in PROFILE_FLAG_NAMES}
    configuration = {
        "schema_version": "tutor-config-1", "hint_policy": policy,
        "generation": {"model": "test-model", "temperature": 0.2, "max_tokens": 400},
        "start": {"mode": "individual", "level": 1, "min_level": 0, "max_level": 4},
        "tutor_rules": {"policy_mode": "tutor", "diagnosis_mode": "provided", "rules_id": "notebook-test",
                        "enforce_word_limit": True, "hide_hint_level": True, **rules},
        "context_defaults": flags, "stage0_context_options": flags,
        "adaptation": {"enabled": True, "after_seconds": 120, "step": 1, "max_level": 4},
    }
    return {
        "configuration": configuration, "config_sha256": configuration_sha256(configuration),
        "rule_id": "judge-rubric-1.0-v2", "judge_model": "judge-model",
        "judge_parameters": {"temperature": 0.0, "max_tokens": 1200, "json_output": True},
    }


def test_task_preparation_freezes_selected_tasks_schema_and_all_conditions(task_options):
    snapshot = public_snapshot()
    manifest = prepare_run(**task_options, condition_id="task-fixed", expected_config=snapshot,
                           request_budget_units_per_hour=60)
    run_dir = task_options["run_dir"]
    all_hashes = task_source_hashes(task_options["tasks_dir"], task_options["task_schema_path"])
    selected_refs = {case.evaluation_only.provenance.instantiated_task_ref.split("#", 1)[0]
                     for case in load_cases(run_dir / "inputs" / "cases.jsonl")}
    assert manifest["source_task_hashes"] == {key: all_hashes[key] for key in selected_refs}
    assert set(all_hashes) - set(manifest["source_task_hashes"])  # unreferenced tasks stay unpinned
    for source, digest in manifest["source_task_hashes"].items():
        assert sha256_file(run_dir / "inputs" / source) == digest
    assert (run_dir / "inputs" / "schemas" / "stack_ai_tutor_task.schema.json").read_bytes() == task_options["task_schema_path"].read_bytes()
    exp = json.loads((run_dir / "inputs" / "experiment.json").read_text(encoding="utf-8"))
    assert exp["condition_id"] == "task-fixed" and exp["allow_task_derived_cases"] is True
    assert exp["request_budget_units_per_hour"] == 60
    assert exp["expected_config_sha256"] == snapshot["config_sha256"]
    cases = load_cases(run_dir / "inputs" / "cases.jsonl")
    assert all(case.tutor_context.diagnosis_source == "synthetic" for case in cases)
    assert all(case.tutor_context.math_rules == [] and case.tutor_context.score is None for case in cases)
    assert all(case.evaluation_only.provenance.response_origin == "synthetic_fixture" for case in cases)
    assert all(case.evaluation_only.verification.mathematics_status == "pending" for case in cases)
    assert prepare_run(**task_options, condition_id="task-fixed", expected_config=snapshot,
                       request_budget_units_per_hour=60) == manifest


def test_selected_task_snapshot_does_not_require_originals(task_options):
    manifest = prepare_run(**task_options)
    shutil.rmtree(task_options["tasks_dir"])
    task_options["task_schema_path"].unlink()
    assert verify_notebook_inputs(task_options["run_dir"]) == manifest
    assert len(write_demo_results(task_options["run_dir"])) == 8


def test_task_preparation_snapshots_only_selected_task_sources(task_options):
    manifest = prepare_run(**{**task_options, "case_ids": ["task-chain-exp-missing-inner-001"]})
    assert set(manifest["source_task_hashes"]) == {"tasks/ableitung_kettenregel_exp_001.json"}
    assert len(list((task_options["run_dir"] / "inputs" / "tasks").glob("*.json"))) == 1


@pytest.mark.parametrize("field", ["task", "schema", "expected_configuration"])
def test_changed_frozen_source_is_rejected(task_options, field):
    manifest = prepare_run(**task_options, expected_config=public_snapshot())
    paths = {
        "task": task_options["run_dir"] / "inputs" / next(iter(manifest["source_task_hashes"])),
        "schema": task_options["run_dir"] / "inputs" / "schemas" / "stack_ai_tutor_task.schema.json",
        "expected_configuration": task_options["run_dir"] / "inputs" / "expected_configuration.json",
    }
    path = paths[field]
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(RunnerError, match="Frozen notebook input"):
        verify_notebook_inputs(task_options["run_dir"])


def test_manifest_configuration_must_match_frozen_full_snapshot(task_options):
    prepare_run(**task_options, expected_config=public_snapshot())
    path = task_options["run_dir"] / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["expected_configuration"]["judge_model"] = "different-judge"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(RunnerError, match="frozen snapshot"):
        verify_notebook_inputs(task_options["run_dir"])


def test_changed_task_source_requires_new_run_even_if_selected_case_unchanged(task_options):
    prepare_run(**task_options)
    path = next(task_options["tasks_dir"].glob("*.json"))
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(RunnerError, match="Konfiguration geaendert"):
        prepare_run(**task_options)


@pytest.mark.parametrize("field,value", [
    ("condition_id", "changed"), ("use_server_context", True),
    ("interaction_script", [{"message": "continue", "elapsed_seconds": 120}]),
    ("request_budget_units_per_hour", 40),
])
def test_condition_changes_never_overwrite_notebook_run(task_options, field, value):
    prepare_run(**task_options)
    before = (task_options["run_dir"] / "plan.jsonl").read_bytes()
    with pytest.raises(RunnerError, match="Konfiguration geaendert"):
        prepare_run(**{**task_options, field: value})
    assert (task_options["run_dir"] / "plan.jsonl").read_bytes() == before


@pytest.mark.parametrize("changes", [
    {"allow_task_derived_cases": False}, {"allow_unverified_cases": False},
    {"level_mode": "server_start", "hint_levels": [0, 1]},
    {"expected_config": {"configuration": {}, "config_sha256": "0" * 64}},
])
def test_invalid_task_conditions_write_no_run(task_options, changes):
    with pytest.raises(ValueError):
        prepare_run(**{**task_options, **changes})
    assert not task_options["run_dir"].exists()


def test_history_is_allowed_only_for_scripted_sessions(task_options):
    flags = {**task_options["custom_flags"], "include_chat_history": True}
    script = [{"message": "I do not understand", "elapsed_seconds": 150, "confusion_signal": True}]
    manifest = prepare_run(**{**task_options, "custom_flags": flags, "interaction_script": script})
    jobs = load_plan(task_options["run_dir"])
    assert manifest["counts"]["jobs"] == 16
    assert jobs[1]["turn_index"] == 1 and jobs[1]["depends_on_job_id"] == jobs[0]["job_id"]
    assert jobs[1]["request_payload"]["simulation_elapsed_seconds"] == 150
    assert "student_answer" not in jobs[1]["request_payload"]
    assert jobs[1]["stack_context"]["student_answer"] == jobs[0]["request_payload"]["stack"]["student_answer"]


def test_server_start_demo_never_invents_individual_selection(task_options):
    prepare_run(**{**task_options, "hint_levels": [0], "level_mode": "server_start", "expected_config": public_snapshot(),
                   "interaction_script": [{"message": "continue", "elapsed_seconds": 300}]})
    records = write_demo_results(task_options["run_dir"])
    assert len(records) == 8
    assert all(record["outcome"] == "not_executed" and record["returned"] is None for record in records)
    assert all(record["effective_hint_level"] is None and record["duration_ms"] is None for record in records)
    assert build_report(task_options["run_dir"])["coverage"]["responses_total"] == 0


def test_scripted_demo_keeps_fixed_levels_without_adaptation(task_options):
    prepare_run(**{**task_options, "hint_levels": [0], "interaction_script": [
        {"message": "I do not understand", "elapsed_seconds": 300, "confusion_signal": True},
        {"message": "More please", "hint_level": 1},
    ]})
    records = write_demo_results(task_options["run_dir"])
    assert [record["effective_hint_level"] for record in records[:3]] == [0, 0, 1]
    assert all(record["returned"]["adaptation"] is None and record["returned"]["llm_operations"] is None for record in records)
    assert all(record["returned"]["prompt_messages"] == [] for record in records if record["turn_index"])


def test_demo_active_policy_snapshot_is_not_a_server_observation(task_options):
    snapshot = public_snapshot()
    snapshot["configuration"]["hint_policy"]["0"]["max_words"] = 30
    snapshot["config_sha256"] = configuration_sha256(snapshot["configuration"])
    prepare_run(**task_options, expected_config=snapshot)
    records = write_demo_results(task_options["run_dir"])
    diagnostic = next(record for record in records if record["effective_hint_level"] == 0)
    assert diagnostic["returned"]["hint_policy"]["max_words"] == 30
    assert diagnostic["returned"]["policy_origin"] == "offline_snapshot_not_observed"
    assert diagnostic["returned"]["prompt_messages"] is None


def test_preview_is_absent_for_unknown_start_defaults_and_followups():
    assert preview_messages({"stack": {}, "hint_level": None}) == []
    assert preview_messages({"stack": {"question_id": "x"}, "hint_level": 1}) == []
    assert preview_messages({"message": "continue", "hint_level": 1, "context_options": {}}) == []


@pytest.mark.parametrize("mode,fetch", [("demo", True), ("analyze", True), ("live", False)])
def test_configuration_read_gate_does_not_touch_network(mode, fetch):
    def forbidden(*args):
        pytest.fail("Configuration gate must not dispatch")

    assert fetch_server_configuration("http://tutor.test", mode=mode, fetch=fetch, transport=forbidden) is None


def test_configuration_fetch_and_offline_load_keep_only_public_fields(tmp_path, monkeypatch):
    snapshot = public_snapshot()
    calls = []
    token = "never-recorded-notebook-token"
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", token)

    def transport(method, url, payload, timeout):
        calls.append((method, url, payload))
        return 200, {**snapshot, "authorization": token, "extra": "discard"}, None, ""

    returned = fetch_server_configuration("http://tutor.test", mode="live", fetch=True, transport=transport)
    assert returned == snapshot and calls == [("GET", "http://tutor.test/api/evaluation/config", None)]
    assert token not in json.dumps(returned)
    path = tmp_path / "public.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    assert load_expected_configuration(path) == snapshot


def test_configuration_fetch_uses_transport_header_without_logging_token(monkeypatch):
    import requests

    snapshot = public_snapshot()
    calls = []
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-test-token")

    class Response:
        status_code = 200

        def json(self):
            return snapshot

    def get(url, **kwargs):
        calls.append(kwargs)
        return Response()

    monkeypatch.setattr(requests, "get", get)
    assert fetch_server_configuration("http://tutor.test", mode="live", fetch=True) == snapshot
    assert calls[0]["headers"] == {"X-Evaluation-Token": "private-test-token"}
    assert calls[0]["verify"] is True and calls[0]["allow_redirects"] is False


@pytest.mark.parametrize("status,body", [(401, {"detail": "private-key"}), (200, {"configuration": {}, "config_sha256": "0" * 64})])
def test_configuration_errors_never_expose_upstream_text(status, body):
    with pytest.raises(RunnerError) as raised:
        fetch_server_configuration("http://tutor.test", mode="live", fetch=True,
                                   transport=lambda *args: (status, body, None, "private-key"))
    assert "private-key" not in str(raised.value)


def test_public_judge_metadata_cannot_echo_local_credential(monkeypatch):
    snapshot = public_snapshot()
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "private-evaluation-credential")
    snapshot["judge_model"] = "private-evaluation-credential"
    with pytest.raises(RunnerError, match="Invalid public"):
        fetch_server_configuration("http://tutor.test", mode="live", fetch=True,
                                   transport=lambda *args: (200, snapshot, None, ""))

