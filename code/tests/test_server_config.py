"""Tests für evaluation/server_config.py (in Rückbau A.7.3 verschoben).

Der geschützte Config-GET ist ein explizites Lese-Gate; Public-Snapshots
dürfen keine Credentials enthalten. Alle Tests sind offline (Transport gemockt).
"""

import json

import pytest

from evaluation.corpus import configuration_sha256
from evaluation.models import PROFILE_FLAG_NAMES
from evaluation.runner import CODE_DIR, RunnerError
from evaluation.server_config import fetch_server_configuration, load_expected_configuration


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
