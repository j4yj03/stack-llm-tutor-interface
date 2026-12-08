import os

# Hermetische Tests: Tests dürfen nicht von der Entwickler-.env oder
# Shell-/IDE-Exports beeinflusst werden. Diese dokumentierten Defaults
# werden with force-set (nicht setdefault) festgenagelt und müssen VOR dem
# ersten App-Import stehen, damit app.config sie beim Modulladen wählt.
_TEST_ENV_DEFAULTS = {
    "TUTOR_LLM_API_MODE": "saia",
    "TUTOR_LLM_BASE_URL": "https://chat-ai.academiccloud.de/v1",
    "TUTOR_LLM_API_KEY": "",
    "TUTOR_LLM_MODEL": "qwen3.8-27b",
    "TUTOR_LLM_ALLOWED_MODELS": "",
    "TUTOR_LLM_TEMPERATURE": "0.2",
    "TUTOR_LLM_MAX_TOKENS": "400",
    "TUTOR_LLM_TIMEOUT": "180",
    "TUTOR_LLM_RETRY_DELAY": "2",
    "TUTOR_LLM_DISABLE_THINKING": "1",
    "MAX_STUDENT_ANSWER_LENGTH": "2000",
    "MAX_QUESTION_TEXT_LENGTH": "5000",
    "MAX_CHAT_MESSAGE_LENGTH": "2000",
    "MAX_HISTORY_MESSAGES": "12",
    "MAX_HINT_LEVEL": "4",
    "CONTEXT_OPTIONS": (
        "question_text,student_answer,diagnosis_code,prt_feedback,"
        "learning_goals,solution_steps,final_answer,chat_history"
    ),
    "TUTOR_STAGE0_CONTEXT_OPTIONS": (
        "question_text,student_answer,learning_goals,math_rules,chat_history"
    ),
    "TUTOR_RULES_ID": "default-policy",
    "TUTOR_START_LEVEL": "1",
    "TUTOR_START_MODE": "fixed",
    "TUTOR_DIAGNOSIS_MODE": "provided",
    "TUTOR_POLICY_MODE": "tutor",
    "TUTOR_RESPONSE_FORMAT": "text",
    "TUTOR_ASK_ACTIVATING_QUESTION": "1",
    "TUTOR_HIDE_HINT_LEVEL": "1",
    "TUTOR_ENFORCE_WORD_LIMIT": "1",
    "TUTOR_LATEX_NOTATION": "1",
    "TUTOR_ADAPTIVE_ENABLED": "0",
    "TUTOR_ADAPTIVE_AFTER_SECONDS": "120",
    "TUTOR_ADAPTIVE_STEP": "1",
    "TUTOR_ADAPTIVE_MAX_LEVEL": "4",
    "TUTOR_ADAPTIVE_CONFUSION_PHRASES": (
        "ich verstehe nicht,keine ahnung,ich weiss nicht,no idea"
    ),
    "HINT_LEVELS_PATH": "config/hint_levels.json",
    "DEBUG_MODE": "1",
    "EVALUATION_API_ENABLED": "0",
    "EVALUATION_LLM_BASE_URL": "",
    "EVALUATION_LLM_API_KEY": "",
    "EVALUATION_LLM_API_MODE": "",
    "EVALUATION_JUDGE_LLM": "",
    "EVALUATION_JUDGE_TEMPERATURE": "0.0",
    "EVALUATION_JUDGE_MAX_TOKENS": "1200",
}
for _name, _value in _TEST_ENV_DEFAULTS.items():
    os.environ[_name] = _value
# Individuelle Stufen-/Policy-Overrides dürfen Tests nie erreichen.
for _level in range(33):
    for _field in (
        "NAME", "GOAL", "MAX_WORDS", "MAX_SOLUTION_STEPS",
        "INCLUDE_SOLUTION_STEPS", "INCLUDE_FINAL_ANSWER",
        "MAY_INCLUDE", "MUST_NOT_INCLUDE",
    ):
        os.environ.pop(f"TUTOR_LEVEL_{_level}_{_field}", None)
os.environ.pop("TUTOR_HINT_POLICY_JSON", None)

import json
from pathlib import Path

import pytest

from app.chat_store import ChatStore
from app.database import initialize_database
from app.hint_policy import HintPolicy
from app.prompt_builder import PromptBuilder
from app.schemas import StackContext


@pytest.fixture
def hint_policy_path(tmp_path: Path) -> Path:
    source = Path("config/hint_levels.json")
    target = tmp_path / "hint_levels.json"
    target.write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8"
    )
    return target


@pytest.fixture
def hint_policy(
    hint_policy_path: Path
) -> HintPolicy:
    return HintPolicy(hint_policy_path)


@pytest.fixture
def prompt_builder(
    hint_policy: HintPolicy
) -> PromptBuilder:
    return PromptBuilder(hint_policy)


@pytest.fixture
def stack_context() -> StackContext:
    return StackContext(
        question_id="chain_rule_001",
        question_text=(
            "Differenzieren Sie "
            "f(x)=-5e^(x^2-2e^x)."
        ),
        student_answer=(
            "-5*exp(x^2-2*exp(x))"
        ),
        diagnosis_code=(
            "missing_inner_derivative"
        ),
        prt_feedback=(
            "Die innere Ableitung fehlt."
        ),
        score=0.0,
        learning_goals=[
            "Kettenregel anwenden"
        ],
        math_rules=[
            "Für exp(g(x)) gilt "
            "exp(g(x))*g'(x)."
        ],
        solution_steps=[
            "Innere Funktion bestimmen",
            "Innere Funktion ableiten",
            "Kettenregel anwenden"
        ],
        final_answer=(
            "-5*exp(x^2-2*exp(x))"
            "*(2*x-2*exp(x))"
        )
    )


@pytest.fixture
def chat_store(tmp_path: Path) -> ChatStore:
    database_path = tmp_path / "test.db"
    initialize_database(database_path)
    return ChatStore(database_path)