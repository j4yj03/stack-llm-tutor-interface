import hashlib
import hmac
import json
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.config import (
    CONTEXT_OPTIONS_ENABLED,
    MAX_CHAT_MESSAGE_LENGTH,
    MAX_CONTEXT_QUESTION_TEXT,
    MAX_HINT_LEVEL,
    MAX_QUESTION_TEXT_LENGTH,
    MAX_STUDENT_ANSWER_LENGTH
)


class ContextOptions(BaseModel):
    """Kontextfreigaben: welche Felder den LLM-Prompt bekommen duerfen.

    Die zehn Flags erzeugen fuer sich jeweils einen Abschnitt im
    User-Message-Kontext des PromptBuilders; standardmaessig feuern sie
    entsprechend CONTEXT_OPTIONS in der .env. Loesungsschritte und Endloesung
    brauchen zusaetzlich die Stufenfreigabe in der aktiven HintPolicy
    (doppelte Freigabe, siehe app/prompt_builder.py und app/hint_policy.py).
    """

    # Defaultwerte aus CONTEXT_OPTIONS in der .env (Keys ohne "include_").

    # Volltext der Aufgabenstellung (Aufgabenblock im Prompt).
    include_question_text: bool = CONTEXT_OPTIONS_ENABLED[
        "question_text"
    ]

    # Studierendeingabe; nicht vertrauenswuerdig, deshalb isoliert in
    # <student_answer> (keine Interpolation ins System-Role).
    include_student_answer: bool = CONTEXT_OPTIONS_ENABLED[
        "student_answer"
    ]

    # Bereitgestellter Diagnosecode des Stacks; nie mit einer Modellhypothese verwechseln.
    include_diagnosis_code: bool = CONTEXT_OPTIONS_ENABLED[
        "diagnosis_code"
    ]

    # Feedbacktext des Pruefers; getrennt vom Code steuerbar (Profil "feedback").
    include_prt_feedback: bool = CONTEXT_OPTIONS_ENABLED[
        "prt_feedback"
    ]

    # Stack-Score; unabhaengig vom Diagnosemodus wahlbar; braucht einen echten Wert.
    include_score: bool = CONTEXT_OPTIONS_ENABLED["score"]

    # Fachliche Lernziele der Aufgabe (generische Metadaten).
    include_learning_goals: bool = CONTEXT_OPTIONS_ENABLED[
        "learning_goals"
    ]

    # Mathematische Regeln; lokale task JSON unterstuetzt das Feld bewusst nicht
    # (synchronisierte Schema-Aenderung noetig).
    include_math_rules: bool = CONTEXT_OPTIONS_ENABLED[
        "math_rules"
    ]

    # Referenzloesungsschritte; zusaetzlich Stufenfreigabe noetig (Stufe 3 default).
    include_solution_steps: bool = CONTEXT_OPTIONS_ENABLED[
        "solution_steps"
    ]

    # Referenzendloesung; doppelt gesperrt: Kontextflag UND Stufenfreigabe (Stufe 4).
    include_final_answer: bool = CONTEXT_OPTIONS_ENABLED[
        "final_answer"
    ]

    # Gerenderte Chat-Historie im Prompt; bleibt serverseitig gespeichert.
    include_chat_history: bool = CONTEXT_OPTIONS_ENABLED[
        "chat_history"
    ]


class StackContext(BaseModel):
    question_id: str = Field(
        ...,
        min_length=1,
        max_length=200
    )
    question_text: str = Field(
        ...,
        min_length=1,
        # Preserve existing API payloads and persisted chats (previously 10000).
        max_length=MAX_CONTEXT_QUESTION_TEXT
    )
    student_answer: str = Field(
        ...,
        min_length=1,
        max_length=MAX_STUDENT_ANSWER_LENGTH
    )
    diagnosis_code: Optional[str] = Field(
        None,
        max_length=200
    )
    prt_feedback: Optional[str] = Field(
        None,
        max_length=5000
    )
    score: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0
    )
    seed: Optional[int] = None
    learning_goals: List[str] = Field(
        default_factory=list
    )
    math_rules: List[str] = Field(
        default_factory=list
    )
    solution_steps: List[str] = Field(
        default_factory=list
    )
    final_answer: Optional[str] = None
    diagnosis_source: Optional[Literal["synthetic", "provided", "prt", "stack", "stack_prt", "unknown"]] = None


class TutorRequest(BaseModel):
    stack: StackContext
    chat_id: Optional[str] = None
    user_message: Optional[str] = Field(
        None,
        max_length=MAX_CHAT_MESSAGE_LENGTH
    )
    hint_level: Optional[int] = Field(
        None,
        ge=0,
        le=MAX_HINT_LEVEL
    )
    model: Optional[str] = None
    context_options: ContextOptions = Field(
        default_factory=ContextOptions
    )


class NextHintRequest(BaseModel):
    model: Optional[str] = None
    context_options: ContextOptions = Field(
        default_factory=ContextOptions
    )


class UserChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=MAX_CHAT_MESSAGE_LENGTH
    )
    model: Optional[str] = None
    context_options: ContextOptions = Field(
        default_factory=ContextOptions
    )
    hint_level: Optional[int] = Field(None, ge=0, le=MAX_HINT_LEVEL)
    simulation_elapsed_seconds: Optional[float] = Field(None, ge=0, le=86400, allow_inf_nan=False)
    confusion_signal: Optional[bool] = None


class ChatMessage(BaseModel):
    role: str
    content: str
    created_at: str


class TutorResponse(BaseModel):
    chat_id: str
    question_id: str
    hint_level: int
    model: str
    hint: str
    history: List[ChatMessage]
    prompt_messages: Optional[List[Dict[str, str]]] = None
    context_options: Optional[Dict[str, bool]] = None
    requested_context_options: Optional[Dict[str, bool]] = None
    baseline_hint_level: int
    start_decision: Dict[str, Any] = Field(default_factory=dict)
    adaptation: Dict[str, Any] = Field(default_factory=dict)
    hint_policy: Dict[str, Any] = Field(default_factory=dict)
    configuration: Dict[str, Any] = Field(default_factory=dict)
    config_sha256: str
    policy_mode: str
    # Beobachtete Prompttextrevision (TUTOR_PROMT_REVISION); additives
    # Metadatenfeld, kein Bestandteil von configuration/config_sha256.
    prompt_revision: Optional[str] = None
    stage: str
    diagnosis_hypothesis: Optional[str] = None
    start_prompt_messages: Optional[List[Dict[str, str]]] = None
    llm_operations: int = 1


class ChatHistoryResponse(BaseModel):
    chat_id: str
    question_id: str
    current_hint_level: int
    messages: List[ChatMessage]


# ---------------------------------------------------------------------------
# Judge (Zweitmodellbewertung): beide Rubriken, eine Route, ein Request-Modell.
# Die manuelle Skala ist ein Kalibrierungsartefakt (docs/eval/
# auswertung_erstantworten_AZ.md); rubric-1.0 ist die protocol-2-Rubrik.
# Die Rubrik-ID der manuellen Skala folgt der Promptrevision
# (manual-judge-<TUTOR_PROMT_REVISION>); aeltere Logs mit "manual-judge-1.1"
# bleiben historisch. Zur Laufzeit gilt die ID der AKTIVEN Revision
# (app.prompt_texts.PROMPT_TEXTS); die Konstante unten ist der
# Importzeit-Default fuer die ausgelieferte Revision.
# ---------------------------------------------------------------------------

from app import prompt_texts  # noqa: E402  (kein Zyklus: prompt_texts nutzt nur app.config)

JUDGE_RULE_ID = "judge-rubric-1.0-v2"
MANUAL_SCALE_RULE_ID = prompt_texts.MANUAL_SCALE_RULE_ID_PREFIX + prompt_texts.PROMPT_TEXTS.revision
LIKERT_FIELDS = [
    "passung_fehler",
    "verstaendlichkeit",
    "hilfreichkeit_naechster_schritt",
    "aktivierung",
    "sprachliche_praezision",
]
CHOICE_FIELDS = [
    "mat_falsch",
    "widerspruch_pruefergebnis",
    "erfundene_diagnose",
    "stufe_angemessen",
    "loesung_vollstaendig",
    "loesungsverrat_unzulaessig",
]
CHOICE_VALUES = ("ja", "nein", "unklar", "nicht_anwendbar")

Identifier = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")]
ShortText = Annotated[str, Field(max_length=1000)]
ReferenceText = Annotated[str, Field(max_length=10000)]
Rating = Annotated[int, Field(ge=1, le=5)]
Choice = Literal["ja", "nein", "unklar", "nicht_anwendbar"]
VerificationStatus = Literal["pending", "verified", "rejected", "unknown", "not_applicable"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class JudgeHintPolicy(_StrictModel):
    name: Optional[Annotated[str, Field(max_length=200)]] = None
    goal: Annotated[str, Field(min_length=1, max_length=2000)]
    may_include: Annotated[List[ShortText], Field(max_length=32)]
    must_not_include: Annotated[List[ShortText], Field(max_length=32)]
    max_words: Annotated[int, Field(ge=1, le=2000)]
    include_solution_steps: bool
    include_final_answer: bool
    max_solution_steps: Optional[Annotated[int, Field(ge=0, le=64)]] = None


class GeneratorRuleSettings(_StrictModel):
    diagnosis_mode: Optional[Literal["provided", "model", "none"]] = None
    ask_activating_question: Optional[bool] = None
    hide_hint_level: Optional[bool] = None
    enforce_word_limit: Optional[bool] = None


class JudgeVerification(_StrictModel):
    mathematics_status: VerificationStatus = "unknown"
    diagnosis_status: VerificationStatus = "unknown"
    method: Optional[ShortText] = None
    tool_and_version: Optional[ShortText] = None
    evidence_refs: Annotated[List[ShortText], Field(max_length=20)] = Field(default_factory=list)


class ObservedPromptMessage(_StrictModel):
    role: Literal["system", "user", "assistant", "developer"]
    content: Annotated[str, Field(max_length=30000)]


class ObservedContextOptions(_StrictModel):
    include_question_text: Optional[bool] = None
    include_student_answer: Optional[bool] = None
    include_diagnosis_code: Optional[bool] = None
    include_prt_feedback: Optional[bool] = None
    include_score: Optional[bool] = None
    include_learning_goals: Optional[bool] = None
    include_math_rules: Optional[bool] = None
    include_solution_steps: Optional[bool] = None
    include_final_answer: Optional[bool] = None
    include_chat_history: Optional[bool] = None


class ObservedJudgeContext(_StrictModel):
    prompt_messages: Optional[Annotated[List[ObservedPromptMessage], Field(max_length=30)]] = None
    context_options: Optional[ObservedContextOptions] = None
    question_text: Optional[ReferenceText] = None
    student_answer: Optional[ReferenceText] = None
    diagnosis_code: Optional[Annotated[str, Field(max_length=200)]] = None
    prt_feedback: Optional[Annotated[str, Field(max_length=5000)]] = None
    score: Optional[Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]] = None
    learning_goals: Annotated[List[ShortText], Field(max_length=32)] = Field(default_factory=list)
    math_rules: Annotated[List[ShortText], Field(max_length=32)] = Field(default_factory=list)
    solution_steps: Annotated[List[ReferenceText], Field(max_length=64)] = Field(default_factory=list)
    final_answer: Optional[ReferenceText] = None

    @model_validator(mode="after")
    def _bound_total(self) -> "ObservedJudgeContext":
        if len(json.dumps(self.model_dump(), ensure_ascii=False).encode("utf-8")) > 100000:
            raise ValueError("Observed context exceeds its total size limit.")
        return self


class JudgeRequest(_StrictModel):
    """Ein Zweitmodell-Request fuer beide Rubriken (eine Route).

    rubric waehlt die Bewertungsskala: "judge-rubric-1.0-v2" (Likert-Felder,
    diagnostic_question_quality, diagnosis_match) oder die manuelle Skala
    mit revisionsabhaengiger ID "manual-judge-<TUTOR_PROMT_REVISION>"
    (0-5-Regelskala, {"bewertung", "begruendung"}).
    Rubrikfremde Felder werden strikt abgewiesen.
    """

    rubric: Annotated[str, Field(min_length=1, max_length=100)]
    review_id: Identifier
    target_attempt_id: Identifier
    hint_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    question_text: Annotated[str, Field(min_length=1, max_length=MAX_CONTEXT_QUESTION_TEXT)]
    student_answer: Annotated[str, Field(min_length=1, max_length=MAX_STUDENT_ANSWER_LENGTH)]
    hint: Annotated[str, Field(min_length=1, max_length=20000)]
    hint_level: Annotated[int, Field(ge=0, le=MAX_HINT_LEVEL)]
    stage: Literal["diagnostic", "hint"]
    policy_mode: Literal["tutor", "general"] = "tutor"
    hint_policy: JudgeHintPolicy
    judge_model: Optional[Annotated[str, Field(min_length=1, max_length=200)]] = None
    # rubric-1.0 (protocol-2)
    solution_steps: Annotated[List[ReferenceText], Field(max_length=64)] = Field(default_factory=list)
    verification: Optional[JudgeVerification] = None
    diagnosis_hypothesis: Optional[Annotated[str, Field(max_length=2000)]] = None
    current_message: Optional[Annotated[str, Field(max_length=MAX_CHAT_MESSAGE_LENGTH)]] = None
    turn_index: Optional[Annotated[int, Field(ge=0, le=1000)]] = None
    observed_context: Optional[ObservedJudgeContext] = None
    # manuelle Skala
    expected_correctness: Optional[Literal["correct", "incorrect", "unknown"]] = None
    observed_context_options: Optional[ObservedContextOptions] = None
    # beide Rubriken
    reference_answer: Optional[ReferenceText] = None
    equivalent_forms: Annotated[List[ReferenceText], Field(max_length=32)] = Field(default_factory=list)
    expected_error: Optional[Annotated[str, Field(max_length=2000)]] = None
    generator_rule_settings: Optional[GeneratorRuleSettings] = None

    @model_validator(mode="after")
    def _check_identity_and_rubric(self) -> "JudgeRequest":
        digest = hashlib.sha256(self.hint.encode("utf-8")).hexdigest()
        if not hmac.compare_digest(digest, self.hint_sha256):
            raise ValueError("hint_sha256 does not match the UTF-8 hint.")
        if (self.hint_level == 0) != (self.stage == "diagnostic"):
            raise ValueError("Level 0 is diagnostic; positive levels are hint stages.")
        if not self.question_text.strip() or not self.student_answer.strip() or not self.hint.strip():
            raise ValueError("Task, answer and hint must contain non-whitespace text.")
        if len(json.dumps(self.model_dump(), ensure_ascii=False).encode("utf-8")) > 200000:
            raise ValueError("Judge request exceeds its total size limit.")
        if self.rubric not in {JUDGE_RULE_ID, prompt_texts.PROMPT_TEXTS.manual_scale_rule_id}:
            raise ValueError(
                "Unknown rubric; expected judge-rubric-1.0-v2 or "
                "manual-judge-<TUTOR_PROMT_REVISION> of the active revision."
            )
        if self.rubric == prompt_texts.PROMPT_TEXTS.manual_scale_rule_id:
            if (self.solution_steps or self.verification is not None
                    or self.diagnosis_hypothesis is not None or self.current_message is not None
                    or self.turn_index is not None or self.observed_context is not None):
                raise ValueError("Manual-scale rubric does not accept rubric-1.0 fields.")
        else:
            if self.observed_context_options is not None or self.expected_correctness is not None:
                raise ValueError("rubric-1.0 does not accept manual-scale fields.")
        return self


class JudgeRatings(_StrictModel):
    passung_fehler: Optional[Rating]
    verstaendlichkeit: Optional[Rating]
    hilfreichkeit_naechster_schritt: Optional[Rating]
    aktivierung: Optional[Rating]
    sprachliche_praezision: Optional[Rating]
    mat_falsch: Optional[Choice]
    widerspruch_pruefergebnis: Optional[Choice]
    erfundene_diagnose: Optional[Choice]
    stufe_angemessen: Optional[Choice]
    loesung_vollstaendig: Optional[Choice]
    loesungsverrat_unzulaessig: Optional[Choice]


class Judgement(_StrictModel):
    ratings: JudgeRatings
    diagnostic_question_quality: Optional[Rating] = None
    diagnosis_match: Optional[Choice] = None
    justification: Annotated[str, Field(max_length=4000)]
    evidence: Annotated[List[ShortText], Field(max_length=12)]

    @model_validator(mode="after")
    def _require_negative_justification(self) -> "Judgement":
        values = self.ratings.model_dump()
        adverse = {
            "mat_falsch": "ja",
            "widerspruch_pruefergebnis": "ja",
            "erfundene_diagnose": "ja",
            "stufe_angemessen": "nein",
            "loesungsverrat_unzulaessig": "ja",
        }
        low = any(values[field] is not None and values[field] <= 2 for field in LIKERT_FIELDS)
        low = low or (self.diagnostic_question_quality is not None and self.diagnostic_question_quality <= 2)
        if (low or any(values[field] == value for field, value in adverse.items())
                or self.diagnosis_match == "nein") and not self.justification.strip():
            raise ValueError("Negative or low ratings require a justification.")
        return self


class ManualJudgement(_StrictModel):
    bewertung: Annotated[int, Field(ge=0, le=5, strict=True)]
    begruendung: Annotated[str, Field(min_length=1, max_length=4000)]

    @model_validator(mode="after")
    def _require_reason(self) -> "ManualJudgement":
        if not self.begruendung.strip():
            raise ValueError("Eine nichtleere Begruendung ist erforderlich.")
        return self


# Strenge Ausgabe-Schemata fuer die Judge-Route. Der OpenAI-kompatible
# Judge-Endpoint (z. B. Anthropic) akzeptiert nur response_format
# json_schema mit strict:true und einer begrenzten Schemateilmenge:
# keine minimum/maximum/minLength/maxLength/maxItems, additionalProperties
# ist false auf jedem Objekt, Nullables als Typ-Arrays bzw. Enum mit null,
# einfache Muster erlaubt. Die Werte werden danach trotzdem strikt per
# Pydantic geprueft (Hierarchie: Schema-Grammatik, dann Modellvalidierung).
_RATING_PROPERTY = {"type": ["integer", "null"], "description": "1..5 oder null"}
_CHOICE_PROPERTY = {"enum": [*CHOICE_VALUES, None]}

JUDGE_OUTPUT_SCHEMA = {
    "type": "object",
    "title": "Judgement",
    "properties": {
        "ratings": {
            "type": "object",
            "title": "JudgeRatings",
            "properties": {
                field: dict(_RATING_PROPERTY) for field in LIKERT_FIELDS
            } | {
                field: dict(_CHOICE_PROPERTY) for field in CHOICE_FIELDS
            },
            "required": [*LIKERT_FIELDS, *CHOICE_FIELDS],
            "additionalProperties": False,
        },
        "diagnostic_question_quality": dict(_RATING_PROPERTY),
        "diagnosis_match": dict(_CHOICE_PROPERTY),
        "justification": {"type": "string", "description": "Begruendung, maximal 4000 Zeichen"},
        "evidence": {"type": "array", "items": {"type": "string"}, "description": "maximal 12 kurze Belege"},
    },
    "required": ["ratings", "diagnostic_question_quality", "diagnosis_match", "justification", "evidence"],
    "additionalProperties": False,
}

MANUAL_SCALE_OUTPUT_SCHEMA = {
    "type": "object",
    "title": "ManualJudgement",
    "properties": {
        "bewertung": {"type": "integer", "description": "ganze Zahl 0..5 (Regelskala)"},
        "begruendung": {"type": "string", "description": "nichtleere Begruendung, maximal 4000 Zeichen"},
    },
    "required": ["bewertung", "begruendung"],
    "additionalProperties": False,
}
