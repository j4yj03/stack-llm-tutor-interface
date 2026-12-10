"""Prompt-Zusammenbau fuer Tutor und Judge.

Die Textbausteine selbst stehen nicht mehr in diesem Modul, sondern als Daten
in der versionierten Promptdatei (``config/promts/prompts.json``, Revision =
``TUTOR_PROMT_REVISION``; siehe ``app/prompt_texts.py``). Hier bleiben nur
Auswahl, Reihenfolge, Isolation untrusted Inputs und die doppelte
Loesungsfreigabe — also die Logik, nicht der Wortlaut.
"""

import json
from typing import Dict, List, Optional

from app import config, prompt_texts
from app.hint_policy import HintPolicy
from app.runtime_config import effective_context_options
from app.schemas import (
    ContextOptions,
    StackContext,
    JUDGE_RULE_ID,
    JudgeVerification,
)


def active_prompt_texts() -> "prompt_texts.PromptTexts":
    """Aktive Revision; zur Laufzeit gelesen, damit Tests sie ersetzen koennen."""
    return prompt_texts.PROMPT_TEXTS


class PromptBuilder:
    def __init__(
        self,
        hint_policy: HintPolicy
    ) -> None:
        self.hint_policy = hint_policy

    @staticmethod
    def _list_text(values: List[str]) -> str:
        if not values:
            return active_prompt_texts().text("empty_list")

        return "\n".join(
            f"- {value}"
            for value in values
        )

    @staticmethod
    def _add_section(
        sections: List[str],
        title: str,
        content: str
    ) -> None:
        sections.append(
            f"{title}:\n{content}".strip()
        )

    def build_messages(
        self,
        stack: StackContext,
        hint_level: int,
        options: ContextOptions,
        history: List[Dict],
        current_message: Optional[str] = None
    ) -> List[Dict[str, str]]:
        level = self.hint_policy.get(
            hint_level
        )
        options = effective_context_options(options, hint_level)
        texts = active_prompt_texts()

        system_sections = []
        if config.TUTOR_POLICY_MODE == "tutor":
            system_sections.append(texts.fill(
                "role_tutor",
                hint_level=hint_level,
                level_name=level["name"],
                level_goal=level["goal"],
                level_may_include=self._list_text(level["may_include"]),
                level_must_not_include=self._list_text(level["must_not_include"]),
            ).strip())
        else:
            system_sections.append(texts.text("role_general"))

        rules = texts.rules("rules_base")
        if config.TUTOR_DIAGNOSIS_MODE != "model":
            rules.append(texts.text("rule_no_reevaluation"))
        if config.TUTOR_DIAGNOSIS_MODE == "provided":
            rules.extend(texts.rules("rules_diagnosis_provided"))
        elif config.TUTOR_DIAGNOSIS_MODE == "model":
            rules.extend(texts.rules("rules_diagnosis_model"))
        else:
            rules.append(texts.text("rule_diagnosis_none"))

        if config.TUTOR_POLICY_MODE == "tutor":
            rules.append(texts.text("rule_follow_up"))
            if hint_level == config.MIN_HINT_LEVEL:
                rules.append(texts.text("rule_diagnostic_question"))
            if config.TUTOR_HIDE_HINT_LEVEL:
                rules.append(texts.text("rule_hide_hint_level"))
            if config.TUTOR_ENFORCE_WORD_LIMIT:
                rules.append(texts.fill("rule_word_limit", max_words=level["max_words"]))
            if config.TUTOR_ASK_ACTIVATING_QUESTION:
                rules.append(texts.text("rule_activating_question"))
            if config.TUTOR_LATEX_NOTATION:
                rules.append(texts.text("rule_latex_notation"))
            # TUTOR_EXTRA_RULES (B0): erst "all", dann Regeln der aktuellen Stufe;
            # vor der Ausgabeformat-Regel. Literale Textdaten, keine Templates.
            rules.extend(config.TUTOR_EXTRA_RULES.get("all", []))
            rules.extend(config.TUTOR_EXTRA_RULES.get(str(hint_level), []))


        if config.TUTOR_RESPONSE_FORMAT == "structured":
            rules.append(texts.text("rule_structured_output"))
            if config.TUTOR_DIAGNOSIS_MODE == "model":
                rules.append(texts.text("rule_structured_hypothesis_model"))
            else:
                rules.append(texts.text("rule_structured_hypothesis_null"))
        elif config.TUTOR_POLICY_MODE == "tutor":
            rules.append(texts.text("rule_output_tutor"))
        else:
            rules.append(texts.text("rule_output_general"))

        system_sections.append(
            texts.text("rules_heading") + ":\n" + self._list_text(rules)
        )
        system_message = "\n\n".join(system_sections)

        sections: List[str] = []
        diagnosis_source = getattr(stack, "diagnosis_source", None)
        authoritative_prt = diagnosis_source in {"prt", "stack", "stack_prt"}

        if options.include_question_text:
            # Kontextoption "question_text": Aufgabenblock im Prompt.
            self._add_section(
                sections,
                texts.section("question_text"),
                (
                    "<question_text>\n"
                    f"{stack.question_text}\n"
                    "</question_text>"
                )
            )

        if options.include_student_answer:
            # Kontextoption "student_answer": nicht vertrauenswuerdig; bewusst
            # isoliert in <student_answer>, nie im System-Role (Prompt-Injection).
            self._add_section(
                sections,
                texts.section("student_answer"),
                (
                    "<student_answer>\n"
                    f"{stack.student_answer}\n"
                    "</student_answer>"
                )
            )

        if (
            options.include_diagnosis_code
            and stack.diagnosis_code
        ):
            # Kontextoption "diagnosis_code": bereitgestellter Stack-Fehlercode;
            # Label nur mit verifizierter Herkunft PRT-namig (keine Behauptung).
            self._add_section(
                sections,
                texts.section("diagnosis_prt" if authoritative_prt else "diagnosis_provided"),
                stack.diagnosis_code
            )

        if (
            options.include_prt_feedback
            and stack.prt_feedback
        ):
            # Kontextoption "prt_feedback": Feedbacktext; Label nur mit
            # verifizierter Herkunft PRT-namig (keine Beweisbehauptung).
            self._add_section(
                sections,
                texts.section("feedback_prt" if authoritative_prt else "feedback_provided"),
                stack.prt_feedback
            )

        if (
            options.include_score
            and stack.score is not None
        ):
            # Kontextoption "score": Stack-Score; nur echter Wert (auch 0.0),
            # unabhaengig vom Diagnosemodus.
            self._add_section(
                sections,
                texts.section("score"),
                str(stack.score)
            )

        if options.include_learning_goals:
            # Kontextoption "learning_goals": fachliche Lernziele.
            self._add_section(
                sections,
                texts.section("learning_goals"),
                self._list_text(
                    stack.learning_goals
                )
            )

        if options.include_math_rules:
            # Kontextoption "math_rules": mathematische Regeln;
            # lokales Task-JSON unterstuetzt das Feld bewusst nicht.
            self._add_section(
                sections,
                texts.section("math_rules"),
                self._list_text(
                    stack.math_rules
                )
            )

        if (
            options.include_solution_steps
            and level["include_solution_steps"]
        ):
            # Doppelte Freigabe (Teil 1/2): Kontextoption "solution_steps" UND
            # Stufenfreigabe der aktiven HintPolicy muessen beide true sein;
            # bleibt in jedem Modus (tutor/general) verpflichtend.
            steps = stack.solution_steps[:level["max_solution_steps"]]
            if stack.final_answer and not (
                options.include_final_answer and level["include_final_answer"]
            ):
                # A complete answer can also occur inside a verified solution step.
                for index, step in enumerate(steps):
                    if stack.final_answer in step:
                        steps = steps[:index]
                        break
            self._add_section(
                sections,
                texts.section("solution_steps"),
                self._list_text(
                    steps
                )
            )

        if (
            options.include_final_answer
            and level["include_final_answer"]
            and stack.final_answer
        ):
            # Doppelte Freigabe (Teil 2/2): Kontextoption "final_answer" UND
            # Stufenfreigabe; kein Abschnitt kann diese Rechte umgehen.
            self._add_section(
                sections,
                texts.section("final_answer"),
                stack.final_answer
            )

        if current_message is not None:
            # Isolierte aktuelle Nachricht; bleibt sichtbar, auch wenn
            # Historie deaktiviert oder durch das Stage-0-Cap gekappt ist.
            self._add_section(
                sections,
                texts.section("current_message"),
                f"<current_message>\n{current_message}\n</current_message>"
            )

        user_message = "\n\n".join(
            sections
        )

        if not user_message:
            user_message = texts.text("user_message_empty")

        messages: List[Dict[str, str]] = [
            {
                "role": "system",
                "content": system_message
            }
        ]

        if options.include_chat_history:
            # Kontextoption "chat_history": serverseitig gespeicherte Historie
            # (nur user/assistant). Bei deaktivierter Historie bzw. Stage-0-Cap
            # bleibt nur die isolierte <current_message> sichtbar; die aktuelle
            # Nachricht wird hier nicht doppelt eingereiht.
            messages.extend(
                {
                    "role": message["role"],
                    "content": message["content"]
                }
                for message in history
                if (
                    message.get("role")
                    in {"user", "assistant"}
                    and isinstance(
                        message.get("content"),
                        str
                    )
                )
            )

        messages.append(
            {
                "role": "user",
                "content": user_message
            }
        )

        return messages




# ---------------------------------------------------------------------------
# Zweitmodell-Judge: beide Rubriken in EINEM Builder (eine Route).
# Alle User-Abschnitte sind UNTRUSTED DATA (JSON + Escaping unten); der
# Systemtext ist feste Rubrik, kein Datenkanal. Rubrik-IDs sind Identitaet
# und bleiben historisch stabil (Komparabilitaet der Logs).
# ---------------------------------------------------------------------------

# Die Rubriktexte selbst stehen in der Promptrevision
# (config/promts/prompts.json -> <revision>.judge). judge-rubric-1.0-v2 bleibt
# stabile Logidentitaet; die manuelle Skala traegt die revisionsabhaengige ID
# manual-judge-<TUTOR_PROMT_REVISION>, damit die ID den geltenden Rubriktext
# belegt. Aeltere Logs mit manual-judge-1.1 bleiben historisch.


def _judge_section_text(data) -> str:
    text = json.dumps(data, ensure_ascii=True, sort_keys=True)
    return text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def build_judge_messages(payload) -> List[Dict[str, str]]:
    """EIN Prompt-Builder fuer beide Judge-Rubriken (judge-rubric-1.0-v2 und
    manual-judge-<TUTOR_PROMT_REVISION>). Waehlt Systemtext und
    Beweisabschnitte nach `payload.rubric`; alle Abschnitte sind getrennt
    escape-te UNTRUSTED DATA.
    """
    if payload.rubric == active_prompt_texts().manual_scale_rule_id:
        system = active_prompt_texts().judge_text("manual_scale_system")
        sections = {
            "aufgabe": {
                "question_text": payload.question_text,
                "student_answer": payload.student_answer,
            },
            "referenzhypothese": {
                "authority": (
                    "erwartete_korrektheit_ist_reales_stack_ergebnis; "
                    "referenz_und_fehler_sind_unverifizierte_hypothesen"
                ),
                "reference_answer": payload.reference_answer,
                "equivalent_forms": payload.equivalent_forms,
                "expected_correctness": payload.expected_correctness,
                "expected_error": payload.expected_error,
            },
            "beobachteter_kontext": {
                "context_options": payload.observed_context_options.model_dump(
                    exclude_unset=True
                ) if payload.observed_context_options else None,
                "prompt_messages": None,
            },
            "stufenregel": {
                "policy_mode": payload.policy_mode,
                "stage": payload.stage,
                "hint_level": payload.hint_level,
                "hint_policy": payload.hint_policy.model_dump(exclude_unset=True),
                "generator_rule_settings": (
                    payload.generator_rule_settings.model_dump()
                    if payload.generator_rule_settings else None
                ),
            },
            "tutor_output": {"hint": payload.hint},
        }
    else:
        system = active_prompt_texts().judge_text("rubric_system")
        sections = {
            "task_data": {
                "question_text": payload.question_text,
                "student_answer": payload.student_answer,
            },
            "current_interaction": {
                "current_message": payload.current_message,
                "turn_index": payload.turn_index,
            },
            "reference_hypothesis": {
                "authority": "task_derived_hypothesis_not_authoritative",
                "reference_answer": payload.reference_answer,
                "equivalent_forms": payload.equivalent_forms,
                "solution_steps": payload.solution_steps,
                "expected_error": payload.expected_error,
                "reported_verification": (payload.verification or JudgeVerification()).model_dump(),
            },
            "visible_context": payload.observed_context.model_dump(exclude_unset=True)
            if payload.observed_context and payload.observed_context.prompt_messages else None,
            "generator_rules": {
                "policy_mode": payload.policy_mode,
                "stage": payload.stage,
                "hint_level": payload.hint_level,
                "hint_policy_applicability": "active" if payload.policy_mode == "tutor" else "inactive_tutor_policy_reference",
                "hint_policy": payload.hint_policy.model_dump(exclude_unset=True),
                "generator_rule_settings": payload.generator_rule_settings.model_dump() if payload.generator_rule_settings else None,
            },
            "tutor_output": {"hint": payload.hint, "diagnosis_hypothesis": payload.diagnosis_hypothesis},
        }
    parts = []
    for tag, data in sections.items():
        parts.append("<" + tag + ">\n" + _judge_section_text(data) + "\n</" + tag + ">")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]
