import os
import runpy

import pytest

from app import config


def test_default_context_options_match_expected_html_set():
    parsed = config._parse_context_options(
        config._DEFAULT_CONTEXT_OPTIONS
    )

    assert parsed == {
        "question_text": True,
        "student_answer": True,
        "diagnosis_code": True,
        "prt_feedback": True,
        "score": False,
        "learning_goals": True,
        "math_rules": False,
        "solution_steps": True,
        "final_answer": True,
        "chat_history": True,
    }


def test_parse_accepts_include_prefix_and_whitespace():
    parsed = config._parse_context_options(
        " include_score , include_chat_history ,"
    )

    assert parsed["score"] is True
    assert parsed["chat_history"] is True
    assert parsed["learning_goals"] is False


@pytest.mark.parametrize("raw", ["nonsense", "question_text,foo", "SCORES"])
def test_parse_unknown_option_prevents_startup(raw):
    with pytest.raises(RuntimeError, match="Unbekannte Kontextoption"):
        config._parse_context_options(raw)


def test_schema_fields_match_configured_options():
    # Drift-Sicherung: Jede ContextOptions-Option muss in der .env-
    # Konfiguration (Keys ohne include_-Praefix) vorhanden sein.
    from app.schemas import ContextOptions

    fields = {
        name.removeprefix("include_")
        for name in ContextOptions.model_fields
    }

    assert fields == set(config.CONTEXT_OPTIONS_ENABLED.keys())


def test_context_option_defaults_follow_config():
    # Wiring-Prüfung: Die Defaultwerte jeder ContextOptions-Option
    # stammen 1:1 aus CONTEXT_OPTIONS_ENABLED (also aus der .env).
    from app.schemas import ContextOptions

    for name, field in ContextOptions.model_fields.items():
        key = name.removeprefix("include_")
        assert field.default == config.CONTEXT_OPTIONS_ENABLED[key]


@pytest.fixture
def clean_configuration_environment(monkeypatch):
    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: False)
    for name in list(os.environ):
        if name.startswith(("LLM_", "TUTOR_", "EVALUATION_")) or name in {
            "MAX_HINT_LEVEL", "HINT_LEVELS_PATH", "CONTEXT_OPTIONS", "DEBUG_MODE"
        }:
            monkeypatch.delenv(name)


def test_runtime_configuration_defaults(clean_configuration_environment):
    values = runpy.run_path(config.__file__)
    expected = {
        "MIN_HINT_LEVEL": 0,
        "MAX_HINT_LEVEL": 4,
        "DEFAULT_HINT_LEVEL": 1,
        "TUTOR_START_MODE": "fixed",
        "TUTOR_DIAGNOSIS_MODE": "provided",
        "TUTOR_POLICY_MODE": "tutor",
        "TUTOR_RESPONSE_FORMAT": "text",
        "TUTOR_RULES_ID": "default-policy",
        "TUTOR_LLM_TEMPERATURE": 0.2,
        "TUTOR_LLM_MAX_TOKENS": 400,
        "TUTOR_ASK_ACTIVATING_QUESTION": True,
        "TUTOR_HIDE_HINT_LEVEL": True,
        "TUTOR_ENFORCE_WORD_LIMIT": True,
        "TUTOR_LATEX_NOTATION": True,
        "TUTOR_ADAPTIVE_ENABLED": False,
        "TUTOR_ADAPTIVE_AFTER_SECONDS": 120.0,
        "TUTOR_ADAPTIVE_STEP": 1,
        "TUTOR_ADAPTIVE_MAX_LEVEL": 4,
        "TUTOR_ADAPTIVE_CONFUSION_PHRASES": [
            "ich verstehe nicht", "keine ahnung", "ich weiss nicht", "no idea"
        ],
        "EVALUATION_API_ENABLED": False,
        "EVALUATION_API_SECRET": "",
        "EVALUATION_JUDGE_LLM": "",
        "EVALUATION_JUDGE_TEMPERATURE": 0.0,
        "EVALUATION_JUDGE_MAX_TOKENS": 1200
    }
    assert {name: values[name] for name in expected} == expected
    assert values["HINT_LEVELS_PATH"] == config.BASE_DIR / "config" / "hint_levels.json"
    assert values["TUTOR_PROMT_REVISION"] == "r1"
    assert values["PROMPTS_PATH"] == config.BASE_DIR / "config" / "promts" / "prompts.json"
    assert values["TUTOR_STAGE0_CONTEXT_OPTIONS"] == config._parse_context_options(
        "question_text,student_answer,learning_goals,math_rules,chat_history"
    )


@pytest.mark.parametrize("name,value", [
    ("MAX_HINT_LEVEL", "-1"),
    ("MAX_HINT_LEVEL", "33"),
    ("MAX_HINT_LEVEL", "1.5"),
    ("TUTOR_START_LEVEL", "-1"),
    ("TUTOR_START_LEVEL", "5"),
    ("TUTOR_START_MODE", "auto"),
    ("TUTOR_DIAGNOSIS_MODE", "prt"),
    ("TUTOR_POLICY_MODE", "special"),
    ("TUTOR_RESPONSE_FORMAT", "json"),
    ("TUTOR_RULES_ID", " "),
    ("HINT_LEVELS_PATH", ""),
    ("TUTOR_PROMPTS_PATH", ""),
    ("TUTOR_PROMT_REVISION", ""),
    ("TUTOR_PROMT_REVISION", "../r1"),
    ("TUTOR_PROMT_REVISION", "r 1"),
    ("TUTOR_PROMT_REVISION", "r" * 33),
    ("TUTOR_LLM_TEMPERATURE", "nan"),
    ("TUTOR_LLM_TEMPERATURE", "inf"),
    ("TUTOR_LLM_TEMPERATURE", "-0.1"),
    ("TUTOR_LLM_TEMPERATURE", "2.1"),
    ("TUTOR_LLM_MAX_TOKENS", "0"),
    ("TUTOR_LLM_MAX_TOKENS", "32769"),
    ("TUTOR_LLM_MAX_TOKENS", "1.5"),
    ("TUTOR_LLM_DISABLE_THINKING", "maybe"),
    ("TUTOR_LLM_TIMEOUT", "0"),
    ("TUTOR_LLM_RETRY_DELAY", "nan"),
    ("TUTOR_LLM_RETRY_DELAY", "-1"),
    ("TUTOR_ADAPTIVE_ENABLED", "maybe"),
    ("TUTOR_ADAPTIVE_AFTER_SECONDS", "-1"),
    ("TUTOR_ADAPTIVE_AFTER_SECONDS", "inf"),
    ("TUTOR_ADAPTIVE_STEP", "0"),
    ("TUTOR_ADAPTIVE_STEP", "1.5"),
    ("TUTOR_ADAPTIVE_MAX_LEVEL", "5"),
    ("TUTOR_ASK_ACTIVATING_QUESTION", "maybe"),
    ("TUTOR_HIDE_HINT_LEVEL", ""),
    ("TUTOR_ENFORCE_WORD_LIMIT", "maybe"),
    ("TUTOR_LATEX_NOTATION", "maybe"),
    ("TUTOR_STAGE0_CONTEXT_OPTIONS", "answer"),
    ("EVALUATION_API_ENABLED", "maybe"),
    ("EVALUATION_JUDGE_TEMPERATURE", "nan"),
    ("EVALUATION_JUDGE_TEMPERATURE", "2.1"),
    ("EVALUATION_JUDGE_MAX_TOKENS", "0"),
    ("EVALUATION_JUDGE_MAX_TOKENS", "32769")
])
def test_invalid_runtime_environment_fails_startup(
    clean_configuration_environment, monkeypatch, name, value
):
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match=name):
        runpy.run_path(config.__file__)


def test_runtime_environment_controls_are_independent(
    clean_configuration_environment, monkeypatch
):
    environment = {
        "MAX_HINT_LEVEL": "3",
        "TUTOR_START_LEVEL": "0",
        "TUTOR_START_MODE": " INDIVIDUAL ",
        "TUTOR_DIAGNOSIS_MODE": "MODEL",
        "TUTOR_POLICY_MODE": "general",
        "TUTOR_RESPONSE_FORMAT": "structured",
        "TUTOR_RULES_ID": "condition-b",
        "TUTOR_LLM_TEMPERATURE": "2",
        "TUTOR_LLM_MAX_TOKENS": "32768",
        "TUTOR_ADAPTIVE_ENABLED": "yes",
        "TUTOR_ADAPTIVE_AFTER_SECONDS": "0",
        "TUTOR_ADAPTIVE_STEP": "2",
        "TUTOR_ADAPTIVE_MAX_LEVEL": "2",
        "TUTOR_ADAPTIVE_CONFUSION_PHRASES": " No Idea ; KEINE AHNUNG,no idea,, ",
        "TUTOR_ASK_ACTIVATING_QUESTION": "off",
        "TUTOR_HIDE_HINT_LEVEL": "false",
        "TUTOR_ENFORCE_WORD_LIMIT": "0",
        "TUTOR_LATEX_NOTATION": "off",
        "TUTOR_STAGE0_CONTEXT_OPTIONS": "include_question_text;include_score"
    }
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    values = runpy.run_path(config.__file__)
    assert values["MAX_HINT_LEVEL"] == 3
    assert values["DEFAULT_HINT_LEVEL"] == 0
    assert values["TUTOR_START_MODE"] == "individual"
    assert values["TUTOR_DIAGNOSIS_MODE"] == "model"
    assert values["TUTOR_POLICY_MODE"] == "general"
    assert values["TUTOR_RESPONSE_FORMAT"] == "structured"
    assert values["TUTOR_RULES_ID"] == "condition-b"
    assert values["TUTOR_LLM_TEMPERATURE"] == 2.0
    assert values["TUTOR_LLM_MAX_TOKENS"] == 32768
    assert values["TUTOR_ADAPTIVE_ENABLED"] is True
    assert values["TUTOR_ADAPTIVE_AFTER_SECONDS"] == 0.0
    assert values["TUTOR_ADAPTIVE_STEP"] == 2
    assert values["TUTOR_ADAPTIVE_MAX_LEVEL"] == 2
    assert values["TUTOR_ADAPTIVE_CONFUSION_PHRASES"] == ["no idea", "keine ahnung"]
    assert values["TUTOR_ASK_ACTIVATING_QUESTION"] is False
    assert values["TUTOR_HIDE_HINT_LEVEL"] is False
    assert values["TUTOR_ENFORCE_WORD_LIMIT"] is False
    assert values["TUTOR_LATEX_NOTATION"] is False
    assert values["TUTOR_STAGE0_CONTEXT_OPTIONS"] == config._parse_context_options(
        "question_text,score"
    )


@pytest.mark.parametrize("maximum", [0, 2, 6])
def test_start_and_adaptive_levels_use_configured_range(
    clean_configuration_environment, monkeypatch, maximum
):
    monkeypatch.setenv("MAX_HINT_LEVEL", str(maximum))
    monkeypatch.setenv("TUTOR_START_LEVEL", str(maximum))
    values = runpy.run_path(config.__file__)
    assert values["DEFAULT_HINT_LEVEL"] == maximum
    assert values["TUTOR_ADAPTIVE_MAX_LEVEL"] == maximum


@pytest.mark.parametrize("absolute", [False, True])
def test_hint_policy_path_resolves_against_base_directory(
    clean_configuration_environment, monkeypatch, tmp_path, absolute
):
    path = tmp_path / "policy.json" if absolute else "other/policy.json"
    monkeypatch.setenv("HINT_LEVELS_PATH", str(path))
    values = runpy.run_path(config.__file__)
    assert values["HINT_LEVELS_PATH"] == (path if absolute else config.BASE_DIR / path)


@pytest.mark.parametrize("token", ["", "   "])
def test_evaluation_api_requires_credential_when_enabled(
    clean_configuration_environment, monkeypatch, token
):
    monkeypatch.setenv("EVALUATION_API_ENABLED", "1")
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", token)
    with pytest.raises(RuntimeError, match="EVALUATION_LLM_API_KEY"):
        runpy.run_path(config.__file__)


def test_evaluation_configuration_does_not_select_implicit_judge(
    clean_configuration_environment, monkeypatch
):
    monkeypatch.setenv("EVALUATION_API_ENABLED", "true")
    monkeypatch.setenv("EVALUATION_LLM_API_KEY", "offline-test-key")
    values = runpy.run_path(config.__file__)
    assert values["EVALUATION_API_ENABLED"] is True
    assert values["EVALUATION_API_SECRET"] == "offline-test-key"
    assert values["EVALUATION_JUDGE_LLM"] == ""


def test_evaluation_api_secret_falls_back_to_tutor_key(
    clean_configuration_environment, monkeypatch
):
    monkeypatch.setenv("EVALUATION_API_ENABLED", "1")
    monkeypatch.delenv("EVALUATION_LLM_API_KEY", raising=False)
    monkeypatch.setenv("TUTOR_LLM_API_KEY", "offline-tutor-key")
    values = runpy.run_path(config.__file__)
    assert values["EVALUATION_API_SECRET"] == "offline-tutor-key"


def test_config_fails_fast_when_env_file_exists_without_dotenv(monkeypatch):
    # Regression: Fehlendes python-dotenv mit vorhandener code/.env ist keine
    # still begrenzte Konfiguration, sondern ein klarer Startfehler.
    env_file = config.BASE_DIR / ".env"
    if not env_file.exists():
        pytest.skip("Kein lokales .env im Arbeitsbereich")

    import builtins

    real_import = builtins.__import__

    def _without_dotenv(name, *args, **kwargs):
        if name == "dotenv":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _without_dotenv)
    with pytest.raises(RuntimeError, match="python-dotenv ist nicht installiert"):
        runpy.run_path(str(config.__file__))


# TUTOR_EXTRA_RULES (B0/F3): Parser und Startvalidierung.

@pytest.mark.parametrize("raw", ["", "   "])
def test_extra_rules_default_is_empty(raw):
    assert config._parse_extra_rules(raw, 4) == {}


def test_extra_rules_are_normalized_and_canonically_ordered():
    parsed = config._parse_extra_rules(
        ' {"2": [" Regel B "], "0": ["Regel A"], "all": ["Allgemein"]} ', 4
    )
    assert list(parsed) == ["all", "0", "2"]
    assert parsed == {"all": ["Allgemein"], "0": ["Regel A"], "2": ["Regel B"]}


@pytest.mark.parametrize("raw,message", [
    ("{nicht json", "kein gueltiges JSON"),
    ("[]", "JSON-Objekt"),
    ('{"5": ["x"]}', "unbekannte Schluessel"),
    ('{"-1": ["x"]}', "unbekannte Schluessel"),
    ('{"01": ["x"]}', "unbekannte Schluessel"),
    ('{"hint": ["x"]}', "unbekannte Schluessel"),
    ('{"0": []}', "1 bis 8"),
    ('{"0": "text"}', "1 bis 8"),
    ('{"0": ' + str(["r"] * 9).replace("'", '"') + '}', "1 bis 8"),
    ('{"0": [1]}', "nur Strings"),
    ('{"0": ["   "]}', "1 bis 300"),
    ('{"0": ["' + "a" * 301 + '"]}', "1 bis 300"),
    ('{"0": ["zeile\\nzwei"]}', "Steuerzeichen"),
    ('{"0": ["a", "a "]}', "doppelte Regel"),
    ('{"0": ["a"], "0": ["b"]}', "doppelter Schluessel"),
])
def test_extra_rules_invalid_values_fail_fast(raw, message):
    with pytest.raises(RuntimeError, match=message):
        config._parse_extra_rules(raw, 4)


def test_extra_rules_level_range_follows_active_maximum():
    assert config._parse_extra_rules('{"3": ["x"]}', 3) == {"3": ["x"]}
    with pytest.raises(RuntimeError, match="unbekannte Schluessel"):
        config._parse_extra_rules('{"4": ["x"]}', 3)


@pytest.mark.parametrize("raw", ['{"all": ["x"}', '{"0": ["x"]', '{"0": ["x"]}}'])
def test_extra_rules_startup_rejects_malformed_json(clean_configuration_environment, monkeypatch, raw):
    monkeypatch.setenv("TUTOR_EXTRA_RULES", raw)
    with pytest.raises(RuntimeError, match="TUTOR_EXTRA_RULES"):
        runpy.run_path(config.__file__)


def test_extra_rules_startup_loads_configured_value(clean_configuration_environment, monkeypatch):
    monkeypatch.setenv("TUTOR_EXTRA_RULES", '{"0": ["Frage zum Vorgehen."]}')
    values = runpy.run_path(config.__file__)
    assert values["TUTOR_EXTRA_RULES"] == {"0": ["Frage zum Vorgehen."]}
