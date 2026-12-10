"""Opt-in, authenticated configuration and second-model assessment endpoints.

One judge route serves both rubrics (judge-rubric-1.0-v2 and the
revision-derived manual scale `manual-judge-<TUTOR_PROMT_REVISION>`,
selected by the request field `rubric`). Prompt building lives in
app/prompt_builder.py (build_judge_messages); request/response models in
app/schemas.py. This router neither imports the evaluation client nor creates
chats. All task, reference, rule and tutor-output strings are data, never
judge instructions.
"""

import hmac
import json
import logging
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError

from app import config, prompt_texts
from app.hint_policy import HintPolicy
from app.llm import LLMClient, LLMError, LLMRateLimitError, create_llm_client
from app.prompt_builder import build_judge_messages
from app.schemas import (
    JUDGE_OUTPUT_SCHEMA,
    JUDGE_RULE_ID,
    MANUAL_SCALE_OUTPUT_SCHEMA,
    JudgeVerification,
    Judgement,
    JudgeRequest,
    ManualJudgement,
)

logger = logging.getLogger("app.evaluation_api")

MAX_JUDGE_RESPONSE_BYTES = 32768


def require_evaluation_access(request: Request) -> None:
    """Hide disabled routes and compare enabled-route credentials in constant time."""
    if not config.EVALUATION_API_ENABLED:
        raise HTTPException(status_code=404, detail="Not Found")
    expected = config.EVALUATION_API_SECRET
    supplied = request.headers.get("X-Evaluation-Token", "")
    matches = hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))
    if not expected or not matches:
        raise HTTPException(status_code=401, detail="Invalid evaluation credentials.")


def _judge_api_mode() -> str:
    """Effektiver API-Modus des Judges: EVALUATION_LLM_API_MODE
    (leer = TUTOR_LLM_API_MODE). Erlaubt z. B. Tutor auf saia und
    Judge nativ auf anthropic (Messages API, /v1/messages)."""
    return config.EVALUATION_LLM_API_MODE or config.TUTOR_LLM_API_MODE


def _judge_llm_client() -> LLMClient:
    """Judge-Backend: optional separater Evaluation-Endpoint.

    EVALUATION_LLM_BASE_URL/EVALUATION_LLM_API_KEY verteilen die
    Kosten auf eine zweite API; leer bedeutet die konfigurierten
    Tutor-Werte (TUTOR_LLM_BASE_URL/TUTOR_LLM_API_KEY). Der API-Modus
    folgt EVALUATION_LLM_API_MODE (leer = TUTOR_LLM_API_MODE); die
    Modellallowlist bleibt gemeinsam konfiguriert.
    """
    return create_llm_client(
        mode=_judge_api_mode(),
        base_url=config.EVALUATION_LLM_BASE_URL or None,
        api_key=config.EVALUATION_LLM_API_KEY or None,
    )


def _configuration(policy: Optional[HintPolicy] = None) -> dict:
    from app.runtime_config import configuration_hash, public_configuration

    configuration = public_configuration(policy if policy is not None else HintPolicy())
    return {
        "configuration": configuration,
        "config_sha256": configuration_hash(configuration),
        "rule_id": JUDGE_RULE_ID,
        "manual_judge_rule_id": prompt_texts.PROMPT_TEXTS.manual_scale_rule_id,
        # Prompttextrevision der Rubrik (config/promts/prompts.json). Die
        # Rubrik-ID bleibt stabile Logidentitaet; nur zusammen mit dieser
        # Revision ist belegt, welcher Rubriktext tatsaechlich galt.
        "prompt_revision": prompt_texts.PROMPT_TEXTS.revision,
        "judge_model": config.EVALUATION_JUDGE_LLM or None,
        "judge_api_mode": _judge_api_mode(),
        "judge_parameters": {
            "temperature": config.EVALUATION_JUDGE_TEMPERATURE,
            "max_tokens": config.EVALUATION_JUDGE_MAX_TOKENS,
            "json_output": True,
        },
        # Neutraler Hinweis auf einen abweichenden Evaluation-Endpoint;
        # die URL selbst geht nicht in den Snapshot (kein Credential-URL-Leak).
        "judge_base_url_configured": bool(config.EVALUATION_LLM_BASE_URL),
    }


def _unique_object(pairs: list) -> dict:
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate JSON key.")
        value[key] = item
    return value


router = APIRouter(prefix="/api/evaluation", tags=["evaluation"], dependencies=[Depends(require_evaluation_access)])


@router.get("/config")
def evaluation_configuration(request: Request) -> dict:
    return _configuration(getattr(request.app.state, "hint_policy", None))


@router.post("/judge")
def judge_tutor_output(payload: JudgeRequest, request: Request) -> dict:
    """Zweitmodellbewertung in beiden Rubriken (eine Route, Feld `rubric`).

    rubric = "judge-rubric-1.0-v2": Likert-/Choice-Bewertung mit getrennter
    diagnostic_question_quality und diagnosis_match. rubric =
    "manual-judge-<Revision>": 0-5-Regelskala der manuellen Runde
    (Kalibrierungsartefakt, getrennt von Human- und rubric-1.0-Ratings);
    die ID folgt TUTOR_PROMT_REVISION, aeltere Logs bleiben historisch.
    """
    manual_scale = payload.rubric == prompt_texts.PROMPT_TEXTS.manual_scale_rule_id
    configured_model = config.EVALUATION_JUDGE_LLM
    if not configured_model:
        raise HTTPException(status_code=400, detail="An explicit evaluation judge LLM must be configured.")
    model = payload.judge_model or configured_model
    if configured_model not in config.ALLOWED_MODELS or model not in config.ALLOWED_MODELS:
        raise HTTPException(status_code=400, detail="The evaluation judge model is not allowed.")
    identity = _configuration(getattr(request.app.state, "hint_policy", None))
    messages = build_judge_messages(payload)
    started = time.monotonic()
    try:
        raw = _judge_llm_client().chat(
            messages,
            model=model,
            temperature=config.EVALUATION_JUDGE_TEMPERATURE,
            max_tokens=config.EVALUATION_JUDGE_MAX_TOKENS,
            json_output=True,
            json_schema=MANUAL_SCALE_OUTPUT_SCHEMA if manual_scale else JUDGE_OUTPUT_SCHEMA,
        )
    except LLMRateLimitError:
        raise HTTPException(status_code=429, detail="Evaluation judge is rate limited.") from None
    except LLMError as error:
        logger.warning(
            "judge %s generation failed: %s: %s", payload.review_id,
            type(error).__name__, str(error)[:200],
        )
        raise HTTPException(status_code=502, detail="Evaluation judge generation failed.") from None
    try:
        if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_JUDGE_RESPONSE_BYTES:
            raise ValueError("Invalid judge response size.")
        parsed = json.loads(raw, object_pairs_hook=_unique_object)
        if manual_scale:
            outcome = ManualJudgement.model_validate(parsed)
        else:
            outcome = Judgement.model_validate(parsed)
            if payload.stage == "hint" and outcome.diagnostic_question_quality is not None:
                raise ValueError("Diagnostic question quality is not applicable to a hint stage.")
        json.dumps(outcome.model_dump(), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError, ValidationError) as error:
        logger.warning(
            "judge %s invalid structured judgement: %s | raw_len=%s | head=%r | tail=%r",
            payload.review_id, error,
            len(raw) if isinstance(raw, str) else None,
            (raw or "")[:200], (raw or "")[-120:],
        )
        raise HTTPException(status_code=502, detail="Evaluation judge returned an invalid structured judgement.") from None
    base = {
        **identity,
        "review_id": payload.review_id,
        "target_attempt_id": payload.target_attempt_id,
        "hint_sha256": payload.hint_sha256,
        "hint_level": payload.hint_level,
        "stage": payload.stage,
        "judge_model": model,
        "prompt_messages": messages,
        "raw_response": raw,
        "generation": {
            "requested_model": model,
            "model_alias": model,
            "model_alias_source": "requested_alias",
            "llm_backend": _judge_api_mode(),
            "requested_temperature": config.EVALUATION_JUDGE_TEMPERATURE,
            "requested_max_tokens": config.EVALUATION_JUDGE_MAX_TOKENS,
            "json_output": True,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "provider_model_id": None,
            "provider_request_id": None,
            "model_digest": None,
            "token_usage": None,
            "upstream_attempt_count": None,
            "finish_reason": None,
            "effective_thinking_mode": None,
        },
    }
    if manual_scale:
        return {
            **base,
            "manual_judge_rule_id": prompt_texts.PROMPT_TEXTS.manual_scale_rule_id,
            "execution_source": "live_manual_judge_api",
            "manual_judgement": outcome.model_dump(),
        }
    return {
        **base,
        "policy_mode": payload.policy_mode,
        "execution_source": "live_judge_api",
        "reference_authority": "task_derived_hypothesis_not_authoritative",
        "verification": (payload.verification or JudgeVerification()).model_dump(),
        "judgement": outcome.model_dump(),
    }
