"""JSON-Konfiguration und CLI-Editor offline, ohne Zugriff auf reale Einstellungen."""

import importlib.util
import json
import runpy
from pathlib import Path

import pytest

from app import config

TOOL = Path(__file__).resolve().parents[1] / "tools" / "configtools.py"
spec = importlib.util.spec_from_file_location("configtools", TOOL)
assert spec is not None and spec.loader is not None
configtools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(configtools)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    file = tmp_path / "settings.json"
    file.write_text("{}\n", encoding="utf-8")
    monkeypatch.setenv("TUTOR_SETTINGS_PATH", str(file))
    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: False)
    return file


def test_cli_settings_take_effect_and_env_wins(settings, monkeypatch):
    monkeypatch.delenv("TUTOR_START_LEVEL", raising=False)
    monkeypatch.delenv("TUTOR_START_MODE", raising=False)
    monkeypatch.delenv("TUTOR_ASK_ACTIVATING_QUESTION", raising=False)
    assert configtools.main(["--settings", str(settings), "set", "TUTOR_START_LEVEL", "2"]) == 0
    assert configtools.main(["--settings", str(settings), "set", "TUTOR_START_MODE", "individual"]) == 0
    assert configtools.main(["--settings", str(settings), "set", "TUTOR_ASK_ACTIVATING_QUESTION", "false"]) == 0
    values = runpy.run_path(config.__file__)
    assert values["DEFAULT_HINT_LEVEL"] == 2
    assert values["TUTOR_START_MODE"] == "individual"
    assert values["TUTOR_ASK_ACTIVATING_QUESTION"] is False
    monkeypatch.setenv("TUTOR_START_LEVEL", "3")
    assert runpy.run_path(config.__file__)["DEFAULT_HINT_LEVEL"] == 3
    assert configtools.main(["--settings", str(settings), "unset", "TUTOR_START_MODE"]) == 0
    assert runpy.run_path(config.__file__)["TUTOR_START_MODE"] == "fixed"


def test_invalid_values_and_secrets_never_written(settings):
    original = settings.read_bytes()
    for name, value in [
        ("TUTOR_LLM_API_KEY", "secret"), ("TUTOR_LLM_BASE_URL", "https://example.org"),
        ("MAX_HINT_LEVEL", "true"), ("TUTOR_LLM_TEMPERATURE", "NaN"),
    ]:
        assert configtools.main(["--settings", str(settings), "set", name, value]) == 1
        assert settings.read_bytes() == original
    assert configtools.main(["--settings", str(settings), "set", "MAX_HINT_LEVEL", "33"]) == 1
    assert settings.read_bytes() == original


def test_schema_errors_and_external_changes(settings, monkeypatch):
    settings.write_text('{"DEBUG_MODE":true,"DEBUG_MODE":false}', encoding="utf-8")
    with pytest.raises(RuntimeError, match="Doppelter"):
        config.read_settings(settings)
    settings.write_text(json.dumps({"EVALUATION_LLM_API_KEY": "secret"}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="Nicht erlaubte"):
        config.read_settings(settings)
    settings.write_text("{}", encoding="utf-8")
    old_hash = configtools.digest(settings)
    settings.write_text('{"DEBUG_MODE":true}', encoding="utf-8")
    with pytest.raises(ValueError, match="extern geaendert"):
        configtools.save(settings, {"DEBUG_MODE": False}, old_hash)
    assert config.read_settings(settings)["DEBUG_MODE"] is True


def test_json_object_and_malformed_file_fail_fast(settings, monkeypatch):
    monkeypatch.delenv("TUTOR_EXTRA_RULES", raising=False)
    assert configtools.main(["--settings", str(settings), "set", "TUTOR_EXTRA_RULES",
                             '{"0": ["Frage nach dem Vorgehen."]}']) == 0
    assert runpy.run_path(config.__file__)["TUTOR_EXTRA_RULES"] == {
        "0": ["Frage nach dem Vorgehen."]
    }
    settings.write_text("{kaputt", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Konfigurationsdatei"):
        runpy.run_path(config.__file__)


def test_duplicate_keys_in_cli_object_are_rejected(settings):
    before = settings.read_bytes()
    assert configtools.main(["--settings", str(settings), "set", "TUTOR_EXTRA_RULES",
                             '{"0": ["a"], "0": ["b"]}']) == 1
    assert settings.read_bytes() == before
