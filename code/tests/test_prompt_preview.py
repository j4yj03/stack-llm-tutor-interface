"""Tests für evaluation/prompt_preview.py (in Rückbau A.7.3 verschoben).

Die lokale Vorschau ist kein beobachteter Serverprompt; der doppelte
Lösungsschutz (Kontextfreigabe UND Stufenfreigabe) gilt auch hier.
"""

from pathlib import Path

from evaluation.prompt_preview import preview_messages
from evaluation.runner import CODE_DIR

FLAGS = {
    "include_question_text": True, "include_student_answer": True,
    "include_diagnosis_code": False, "include_prt_feedback": False,
    "include_score": False, "include_learning_goals": False,
    "include_math_rules": False, "include_solution_steps": True,
    "include_final_answer": True, "include_chat_history": False,
}


def _payload(level):
    return {
        "stack": {
            "question_id": "ableitung_produktregel_001",
            "question_text": "Gegeben ist die Funktion f(x)=x^2*sin(x).",
            "student_answer": "2*x*sin(x)",
            "solution_steps": ["Produktregel anwenden."],
            "final_answer": "2*x*sin(x)+x^2*cos(x)",
        },
        "hint_level": level,
        "context_options": dict(FLAGS),
    }


def test_preview_uses_the_real_double_guard():
    for level, marker in [(1, None), (3, "LÖSUNGSSCHRITTE"), (4, "MUSTERLÖSUNG")]:
        messages = preview_messages(_payload(level))
        assert messages, "Stufe in der lokalen Policy aktiv: " + str(level)
        user_content = messages[-1]["content"]
        assert ("MUSTERLÖSUNG" in user_content) == (level == 4)
        assert ("LÖSUNGSSCHRITTE" in user_content) == (level >= 3)


def test_preview_is_absent_for_unknown_start_defaults_and_followups():
    assert preview_messages({"stack": {}, "hint_level": None}) == []
    assert preview_messages({"stack": {"question_id": "x"}, "hint_level": 1}) == []
    assert preview_messages({"message": "continue", "hint_level": 1, "context_options": {}}) == []
