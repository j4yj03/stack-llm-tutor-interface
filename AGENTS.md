# AGENTS.md

Last synchronized with the workspace implementation: 2026-12-10.
This describes the prototype, not a guarantee about deployment configuration.

## Purpose

This repository implements a prototype LLM tutor for digital mathematics tasks in Moodle/STACK.

The system follows a strict separation of responsibilities:

- **Moodle/STACK or another symbolic system** provides authoritative mathematical
  assessment when actually integrated and evidenced; a Tutor link does not grade
- **FastAPI** exposes the web interface and REST API
- **PromptBuilder** combines task data, diagnosis, hint policy, context options, and chat history
- **The LLM** formulates diagnostic questions/hints and, in an explicit model
  condition, uncertain error hypotheses; it is not the authoritative evaluator
- **SQLite** stores sessions, messages, current level, immutable initial baseline
  and session state
- **JSON Schema** validates local task definitions
- **The evaluation suite and the experiment notebook** compare explicit context, rule,
  generation, start and adaptation conditions through the API; technical checks,
  disclosure indicators, human ratings and optional second-model ratings stay separate

The research focus is useful, appropriately graduated support and controlled
comparison of pedagogical rules, not treating current defaults as proven optimal.

The first empirical study can use authored task/answer/reference hypotheses
without a PRT. Real live outputs on synthetic cases are empirical observations;
hand-written demos are not. Pending references and expected errors remain
hypotheses, never fabricated STACK evidence. Learning effectiveness, motivation,
PRT accuracy and wider deployment readiness are not established by this tooling.

---

## Core Design Principles

When modifying this repository, preserve the following principles:

1. STACK or another symbolic system remains the authoritative mathematical assessment component
2. Actually supplied verified STACK/PRT or symbolic results remain binding; an uncertain model hypothesis or synthetic label is not such a result
3. Hint levels and pedagogical rules are generic, centrally configurable experimental conditions, not hardcoded task-specific escalation
4. Task-specific data and generic tutor policy must remain separate
5. Context fields must be individually configurable
6. Solution steps and final answers require both context permission and hint-level permission
7. Chat history is stored server-side
8. LLM backends must be replaceable
9. API credentials must never be committed
10. External services must be mocked in unit tests
11. The Moodle-compatible `/start` endpoint must remain available unless a migration is provided
12. Code must remain compatible with the Python version declared by the project
13. Evaluation must never start live LLM calls implicitly; demo data must not enter research metrics
14. Verification, missing evidence, failed requests, and unknown telemetry must remain explicit
15. Human and judge ratings must not be pooled, imported as each other, or combined into a compensating overall grade
16. Adaptation requires a new interaction and corroborating signals; never infer learning from idle or scripted time

---

## Current Architecture

```text
Moodle/STACK or a controlled task/answer case
    -> FastAPI validation and stored context
    -> explicit/fixed start or a separate individual LLM start decision
    -> active generic policy + effective context + optional history/current message
    -> one PromptBuilder path -> replaceable LLM client
    -> successful response/level/state commit
    -> HTML or JSON with observed policy/configuration/decision metadata
```

The evaluation client is separate from the server:

```text
cases + profiles + deployment condition + start selection + explicit script
    -> deterministic session/turn plan and hashes (offline)
    -> authorized health/config preflight and fresh POST /api/tutor/start
    -> dependent /message turns, only after predecessor success
    -> actual outputs/prompts/options/policy/configuration/decisions
    -> automatic checks + human ratings + separately gated optional judge
    -> separate reports and model-/condition-/turn-aware paired comparisons
```

---

## Repository Structure

```text
stack-llm-tutor-interface/
├── code/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── runtime_config.py
│   │   ├── adaptation.py
│   │   ├── evaluation_api.py
│   │   ├── schemas.py
│   │   ├── database.py
│   │   ├── chat_store.py
│   │   ├── hint_policy.py
│   │   ├── prompt_builder.py
│   │   ├── prompt_texts.py
│   │   ├── math_notation.py
│   │   ├── task_loader.py
│   │   ├── llm/
│   │   │   ├── base.py
│   │   │   ├── _http.py
│   │   │   ├── saia.py
│   │   │   ├── ollama.py
│   │   │   └── factory.py
│   │   ├── ollama_client.py
│   │   └── templates/tutor_page.html
│   ├── config/hint_levels.json
│   ├── config/promts/prompts.json  # versioned prompt texts, parent key = revision
│   ├── data/                       # SQLite, not committed
│   ├── evaluation/
│   │   ├── models.py
│   │   ├── corpus.py
│   │   ├── runner.py
│   │   ├── server_config.py
│   │   ├── prompt_preview.py
│   │   ├── checks.py
│   │   ├── report.py
│   │   ├── task_cases.py
│   │   ├── real_cases.py
│   │   ├── judge_export.py
│   │   ├── judge_experiment.py     # Experimentordner, Tutor-/Judge-Runde, Ergebnisse
│   │   ├── extract_summary.py
│   │   ├── judge.py                # rubric-1.0 + manuelle Skala (zusammengeführt)
│   │   ├── __main__.py
│   │   ├── data/                   # cases JSONL and context profiles
│   │   ├── experiments/            # explicit conditions; older protocol-1 presets
│   │   ├── notebooks/
│   │   │   ├── experiment.ipynb        # manuelles Experiment bis Fragebogen-Summary (Demo-Standard)
│   │   │   ├── auswertung.ipynb        # ab Phase 3: Bewertung der Summary, Ergebnisse, Kennzahlen/Plots
│   │   │   └── README.md
│   │   ├── imports/                # raw exports, git-ignored
│   │   ├── runs/                   # run artifacts, git-ignored
│   │   ├── rubric.md
│   │   └── README.md
│   ├── moodle/
│   │   ├── question_variables.txt
│   │   ├── fragetext_castext.html
│   │   ├── prt_feedback.html
│   │   └── README.md
│   ├── schemas/stack_ai_tutor_task.schema.json
│   ├── tasks/
│   │   ├── ableitung_kettenregel_exp_001.json
│   │   ├── ableitung_kettenregel_cos_002.json
│   │   └── ableitung_produktregel_001.json
│   ├── tests/
│   ├── requirements.txt
│   ├── requirements-evaluation.txt
│   ├── pytest.ini
│   ├── .env.example
│   └── README.md
├── docs/
│   ├── evaluation_protocol.md
│   ├── eval/                       # manual evaluation material and analyses
│   │   ├── auswertung_erstantworten_AZ.md
│   │   ├── manual_zu_automatisch.md
│   │   ├── automatisierung_realplan.md
│   │   ├── manuell.xlsx             # manual round sheets (.xlsx local-only, not versioned)
│   │   ├── manuell_erstantworten/  # review workbooks (AZ layout + real Klausur; .xlsx local-only, not versioned)
│   │   └── kettenregel_klausur2_wise25_26/  # authorized attempt export + hypotheses
│   ├── expose/
│   ├── literatur/                  # PDFs and literature notes
│   └── README.md
├── AGENTS.md
├── .gitignore
└── README.md
```

Unless explicitly prefixed with `code/` or `docs/`, module and application-data
paths below are relative to `code/`. The `evaluation/` subsection uses paths
relative to `code/evaluation/`. Run Python application, CLI, and pytest commands
from `code/`; run Moodle snippet tests from the repository root.

Current documentation:

- Setup and overview: `README.md`, `code/README.md`
- API and UI behavior: `code/app/README.md`
- Configuration/overrides: `code/config/README.md`, `code/.env.example`
- Evaluation design: `docs/evaluation_protocol.md` (`eval-protocol-2`)
- Evaluation usage and ratings: `code/evaluation/README.md`, `code/evaluation/rubric.md`
- Manual evaluation: `docs/eval/auswertung_erstantworten_AZ.md`,
  `docs/eval/manual_zu_automatisch.md`, `docs/eval/automatisierung_realplan.md`
- LLM rating of the real round: `docs/eval/auswertung_llm_bewertung_realrunde.md`
- Blinded human re-rating of the real round: summary workbook via
  `code/evaluation/extract_summary.py` (judge columns hidden with white font);
  request draft `docs/eval/manuell_erstantworten/email_professor_blind_rating.md`
- Prompt composition: `docs/prompt_datenquellen.md`
- Moodle field integration: `code/moodle/README.md`
- Research documents: `docs/expose/expose_4.pdf`, `docs/literatur/literatur.md`

Some architecture and infrastructure notes in `docs/` describe older Ollama/
LiteLLM states. Do not treat them as current operational instructions.
Historical experiment presets/manifests keep their own protocol version;
do not retroactively rename or edit old identities to match new studies.

---

## Module Responsibilities

### `app/main.py`

This is the FastAPI entry point.

It currently:

- initializes the SQLite database
- loads and validates task definitions
- creates or resumes tutor chats
- validates task IDs and diagnosis codes
- selects an allowed model
- creates `StackContext` instances
- selects an explicit/fixed/individual start and preserves its initial baseline
- decides optional adaptation at the next interaction, not on a background timer
- invokes the prompt builder
- invokes the LLM client
- stores generated messages
- renders the HTML tutor page
- exposes structured REST endpoints

Existing endpoints:

```text
GET  /health
GET  /tasks
GET  /start
POST /tutor/{chat_id}/message
POST /tutor/{chat_id}/retry
POST /api/tutor/start
POST /api/tutor/{chat_id}/next-hint
POST /api/tutor/{chat_id}/message
GET  /api/tutor/{chat_id}/history
GET  /api/evaluation/config     # opt-in, authenticated, no provider operation
POST /api/evaluation/judge      # opt-in, authenticated second-model review
POST /api/evaluation/judge       # opt-in, authenticated judge (rubric + manual scale)
```

Do not remove or rename these routes without updating tests, documentation, templates, and Moodle integration.

#### `/start`

`GET /start` is the Moodle/STACK adapter.

Expected parameters:

```text
qid
diagnosis
ans1
hint_level (optional, 0..MAX_HINT_LEVEL; explicit value overrides start selection)
model
chat_id
question_text (optional, full instantiated Moodle task text)
funktion (optional, instantiated function; composed with question_text_template)
```

Responsibilities:

1. validate `qid` and `diagnosis`
2. verify that the task exists
3. reject empty or excessively long student answers
4. map unknown diagnoses to `unknown_error`
5. create or load a chat
6. create a `StackContext`
7. generate a hint
8. store the assistant response
9. render `tutor_page.html`

`question_text` (full text) and `funktion` (composed with the task's
`question_text_template`) are mutually exclusive. When the resulting task text
differs from the local `question_text`, it is a Moodle variant: persist the
supplied context and use it for display and all subsequent hints/messages.
The local `model_solution` is example data of a fixed variant and must never
be attached to a variant. `question_text`, `question_text_template` and
`given_data` are generic; the instantiated function always comes from
Moodle/STACK. An existing chat must reject changed task/answer/diagnosis
parameters and lower hint levels.

New sessions without an explicit level use `TUTOR_START_LEVEL` (default 1) in
`fixed` mode. `individual` first calls the LLM for a bounded JSON start decision
within `0..MAX_HINT_LEVEL`, then generates the answer; no silent selection
fallback. API selection uses request `context_options` intersected with the
stage-0 cap and diagnosis mode; HTML uses its configured defaults. Record the
separate actual `start_prompt_messages` and selection options, not a reconstructed
preview. Existing chats without a level retain their current level.
The Moodle snippets send no `hint_level` and therefore follow the configured
fixed/individual server start; a forced fixed level would require adding the
parameter back into the link.

#### HTML chat and prompt debugging

`POST /tutor/{chat_id}/message` accepts HTML form fields `message` and `model`
and re-renders without JavaScript. Default adaptation is disabled; enabled
adaptation may raise the attempted level on this next interaction.
Form parsing requires the pinned `python-multipart` dependency.
Invalid messages do not enter the history. On LLM failure the submitted message
remains stored and the page shows a safe error plus, when HTML debugging is
enabled, the attempted prompt.

`POST /tutor/{chat_id}/retry` is the HTML retry action for a failed generation: it never
re-stores the user question, targets the attempted hint level (form field,
never below the stored level), and on success stores just the new assistant
response. The failed page renders the retry inline next to the unanswered
user question, or in the error box when no chat question exists (typical
`/start` failures). Only an inline retry beside an unanswered user question
disables the chat form's send button. An initial hint failure with no user
question does not disable it. This is UI guidance, not API idempotency or locking.
The endpoint does not verify a durable failure state or consume a retry token;
manually reposting it can generate another assistant response.

The HTML debug area shows the active `prompt_revision` next to the hint-level
selector. The HTML debug area contains a hint-level selector for the current or a higher
level. A successful generation commits the attempted level; failed next-hint
generations leave the stored level unchanged. Lower levels are rejected.

The tutor page renders LaTeX client-side via KaTeX `0.19.0` from the jsDelivr
CDN (SRI `integrity`, `crossorigin="anonymous"`) and sends
`<meta name="referrer" content="no-referrer">` so the `/start` URL with the
student answer is never transmitted as referrer. Without CDN access the page
stays readable plain text. `<pre>`, `<code>` and `<textarea>` are not typeset.
Hints only render when the configurable `TUTOR_LATEX_NOTATION` tutor rule has
requested LaTeX output; the forms remain operable without JavaScript.

For display only, `app/math_notation.py` converts pure STACK/Maxima
expressions to LaTeX with a stdlib-AST whitelist (no eval, no mathematical
evaluation, no new dependencies): the composed `{funktion}` inside the task
block, a pure-expression answer under "Deine Antwort", and chat user messages
whose entire text parses. Unrecognized input (prose, unknown syntax, unknown
`%` constants, `!!`) falls back to raw text/`<code>`. Stored contexts, prompts
and JSON responses keep the original CAS syntax; display conversion must never
change the LLM context or evaluation comparability.

`generate_hint` returns `(hint, messages, diagnosis_hypothesis)`; display actual messages passed
to the client, never rebuild a debug prompt after saving the new response.
JSON generation responses additionally expose `prompt_messages`,
`requested_context_options` versus effective `context_options`,
`baseline_hint_level`, `start_decision`,
`start_prompt_messages`, `adaptation`, effective `hint_policy`, `configuration`,
`config_sha256`, `policy_mode`, `prompt_revision`, `stage`,
`diagnosis_hypothesis` and logical `llm_operations`. `prompt_revision` is
observable metadata outside `configuration`/`config_sha256`; `/health` and the
protected config route report it too. Level 0 is `stage="diagnostic"`; positive levels are `hint`.
Logical operations are not provider attempt counts or token usage.
Individual selection records its effective flags as `start_decision.context_options`.
This debug view is for development, not an authenticated production feature or
a durable request log. History endpoints keep their existing format.

`POST /api/tutor/start` does not mathematically verify supplied context against
STACK. Existing-chat requests compare the declared Pydantic `StackContext`
against persistence and reject changed context or lower levels. This is identity
validation, not authentication or grading. Evaluations start fresh per session;
only explicit script turns reuse that session.

When effective history is disabled, including by a stage-0 cap, the latest user
question remains visible via isolated `current_message`. When history is enabled,
main keeps the current question in raw user history without duplicating it.
Never put these strings in the system role. Structured mode validates exactly
`hint: string` and `diagnosis_hypothesis: string|null`; only model diagnosis mode
permits a string hypothesis. Bounded structured hint/hypothesis lengths are
20000/2000 characters, selection reasons at most 2000. Save only the hint in chat.

---

### `app/config.py`

This module contains central configuration.

Current path settings include:

```text
BASE_DIR
TASK_DIR
SCHEMA_PATH
TEMPLATE_DIR
HINT_LEVELS_PATH
DATABASE_PATH
```

Current model settings include:

```text
TUTOR_LLM_API_MODE
TUTOR_LLM_BASE_URL
TUTOR_LLM_API_KEY
TUTOR_LLM_MODEL
TUTOR_LLM_TEMPERATURE
TUTOR_LLM_MAX_TOKENS
TUTOR_LLM_TIMEOUT
TUTOR_LLM_RETRY_DELAY
TUTOR_LLM_DISABLE_THINKING
ALLOWED_MODELS
```

`TUTOR_LLM_ALLOWED_MODELS` is the comma-separated environment variable used to build
`ALLOWED_MODELS`; the configured default `TUTOR_LLM_MODEL` is always added.

Current limits include:

```text
MAX_STUDENT_ANSWER_LENGTH
MAX_QUESTION_TEXT_LENGTH
MAX_CONTEXT_QUESTION_TEXT
MAX_CHAT_MESSAGE_LENGTH
MAX_HISTORY_MESSAGES
MIN_HINT_LEVEL
MAX_HINT_LEVEL
DEFAULT_HINT_LEVEL
DEBUG_MODE
CONTEXT_OPTIONS
```

`CONTEXT_OPTIONS` (comma/semicolon-separated) selects the default context options of
the tutor flows and the JSON defaults of `ContextOptions` (unknown names
prevent startup). `DEBUG_MODE=1` keeps the prompt/options debugger and the
STACK diagnosis box on the tutor page; it also controls the HTML hint-level
selector. `DEBUG_MODE=0` hides the entire HTML debug area, including that
selector, while the LLM context is unchanged. It does not suppress the JSON
API's debug response fields. While a chat question is
unanswered, the send button of the chat form is disabled and only the
inline retry remains available.

The default selection includes question text, student answer, supplied diagnosis/
feedback, learning goals, solution steps, final answer, and history.
Solution fields remain subject to both context and level permission.
Score and mathematical rules are disabled by default.

`MAX_CONTEXT_QUESTION_TEXT` is derived from `MAX_QUESTION_TEXT_LENGTH` with a
minimum of 10000, not a separate environment override. `MIN_HINT_LEVEL=0` is fixed;
environment `MAX_HINT_LEVEL` is an integer `0..32`, default 4. Default start level
1 is invalid if maximum is 0; explicitly set `TUTOR_START_LEVEL=0` in that case.

Runtime controls and defaults (full reference: `code/config/README.md`):

| Environment control | Default / constraint |
|---|---|
| `TUTOR_LLM_TEMPERATURE`, `TUTOR_LLM_MAX_TOKENS` | `0.2`, `400`; finite `0..2`, integer `1..32768` |
| `TUTOR_LLM_TIMEOUT`, `TUTOR_LLM_RETRY_DELAY` | `180`, `2`; positive integer seconds, finite nonnegative backoff |
| `TUTOR_START_LEVEL`, `TUTOR_START_MODE` | `1`, `fixed`; level in range, `fixed\|individual` |
| `TUTOR_DIAGNOSIS_MODE` | `provided`; `provided\|model\|none` |
| `TUTOR_POLICY_MODE`, `TUTOR_RESPONSE_FORMAT` | `tutor`, `text`; `tutor\|general`, `text\|structured` |
| `TUTOR_RULES_ID` | Nonempty `default-policy` label, not proof of identical rules |
| `TUTOR_ASK_ACTIVATING_QUESTION`, `TUTOR_HIDE_HINT_LEVEL`, `TUTOR_ENFORCE_WORD_LIMIT`, `TUTOR_LATEX_NOTATION` | All true; optional tutor prompt rules, not production output filtering |
| `TUTOR_EXTRA_RULES` | Empty; JSON object with `all` or stage keys and 1-8 literal rules each; tutor mode only; included in `tutor_rules.extra_rules` only when set |
| `TUTOR_STAGE0_CONTEXT_OPTIONS` | `question_text,student_answer,learning_goals,math_rules,chat_history`; cap only, never enable a disabled request flag |
| `TUTOR_ADAPTIVE_ENABLED`, `TUTOR_ADAPTIVE_AFTER_SECONDS` | False, `120`; finite nonnegative threshold |
| `TUTOR_ADAPTIVE_STEP`, `TUTOR_ADAPTIVE_MAX_LEVEL` | `1`, active maximum; positive integer step, ceiling within range |
| `TUTOR_ADAPTIVE_CONFUSION_PHRASES` | `ich verstehe nicht,keine ahnung,ich weiss nicht,no idea`; comma/semicolon list |
| `HINT_LEVELS_PATH`, `TUTOR_HINT_POLICY_JSON` | `config/hint_levels.json`, empty; relative file paths use `BASE_DIR`, JSON overrides existing levels |
| `TUTOR_PROMPTS_PATH`, `TUTOR_PROMT_REVISION` | `config/promts/prompts.json`, `r1`; relative paths use `BASE_DIR`; revision is the parent key, 1-32 chars `[A-Za-z0-9_.-]`, unknown revision fails startup; metadata only, never part of `config_sha256` |
| `EVALUATION_API_ENABLED` | False; enabling without an evaluation credential fails startup |
| `EVALUATION_JUDGE_LLM` | Empty; must be explicitly configured and allowed before judge use |
| `EVALUATION_LLM_BASE_URL`, `EVALUATION_LLM_API_KEY` | Empty; optional separate evaluation API for cost distribution, empty = tutor endpoint/key; `EVALUATION_LLM_API_KEY` (else `TUTOR_LLM_API_KEY`) is also the protected evaluation auth secret; the snapshot exposes only a `judge_base_url_configured` flag, never the URL |
| `EVALUATION_LLM_API_MODE` | Empty = `TUTOR_LLM_API_MODE`; own judge protocol (`saia`/`litellm`/`openai`, `ollama`, `anthropic`/`anthropic_messages`), e.g. native Anthropic Messages API judge (`/v1/messages`, no temperature parameter) beside an SAIA tutor |
| `EVALUATION_JUDGE_TEMPERATURE`, `EVALUATION_JUDGE_MAX_TOKENS` | `0.0`, `1200`; finite `0..2`, integer `1..32768` |

Boolean/mode/numeric controls and unknown context names fail fast. Environment
values are loaded at process start. The active policy in `app.state.hint_policy`
is shared by generation, health and protected config/judge metadata: no file
hot reload or request-level arbitrary policy override. Changes require restart
and a new evaluation condition/run. Do not read or log real `.env` secrets to
refresh documentation.

Do not duplicate these settings in other modules.

Prefer environment variables for deployment-specific configuration.

The currently selected default model is:

```text
qwen3.8-27b
```

It is served by the GWDG SAIA platform. The model inventory was
verified on 2026-09-15 via `GET /v1/models`; model names change,
so re-verify before switching defaults. Do not make live provider calls merely
to refresh documentation.

---

### `app/runtime_config.py` and `app/adaptation.py`

`effective_context_options(options, level)` returns a new `ContextOptions`.
Stage 0 intersects requested flags with its independent cap; `model|none`
removes supplied diagnosis code/feedback. Score remains independently selectable.
The double solution permission is still enforced by PromptBuilder afterwards.

`public_configuration(policy)` returns `schema_version="tutor-config-1"`, all
active levels, generation settings, tutor rules, start, adaptation, history/text
limits, context defaults and stage-0 flags. Changing history retention therefore
changes the configuration identity. `configuration_hash` uses canonical compact sorted
ASCII JSON and SHA-256. No API keys, evaluation tokens, upstream credential URL,
DB path or model allowlist enters the snapshot. `/health` reports the same
`config_sha256`; the protected config route also reports separate judge identity.
Requested thinking/parameters and model aliases are not observed provider internals.

`decide_hint_level` is a pure next-interaction decision: adaptation needs time
threshold **and** corroborating self-report/script signal, caps the increase,
and never lowers a level. Explicit allowed target levels take precedence.
Normal elapsed time uses monotonic time only if persisted `clock_id` matches
the current process UUID. After restart/worker change it is `None`, not inferred
from wall time; active confusion then produces `time_unknown`. No active-work
tracking, timer or autonomous LLM generation. Simulation is per request, not a
sticky time source. Commit level/response/time/decision only after generation
success; user questions may already be stored on failure. Baseline never advances.

### `app/evaluation_api.py`

`GET /api/evaluation/config` and `POST /api/evaluation/judge` are disabled by
default (404). Migration (judge consolidation, 2026-12-09): the former
`POST /api/evaluation/manual-judge` route was merged into
`POST /api/evaluation/judge` — one request model with the required field
`rubric` ("judge-rubric-1.0-v2" or the revision-derived manual-scale ID
`manual-judge-<TUTOR_PROMT_REVISION>`), one prompt builder in
`app/prompt_builder.py` and one response shape per rubric; the old route is
gone (404). Rubric-ID strings, the `manual_judge_rule_id` config key and the
`manual_judgement` response key are unchanged identities. Enabled
routes require `X-Evaluation-Token`, checked against the server
evaluation credential (`EVALUATION_LLM_API_KEY`, otherwise `TUTOR_LLM_API_KEY`
as the same fallback the judge uses); missing/wrong credentials give 401. The
client reads the same credential chain; notebooks load it from `code/.env`.
Reusing the provider key as the auth secret is acceptable for the local
prototype, not for networked deployments. The same guard
protects JSON follow-up simulation fields (`simulation_elapsed_seconds` finite
`0..86400`, optional `confusion_signal`). Ordinary tutor/debug routes remain
unauthenticated; evaluation auth is not complete production access control.
The config route also reports `manual_judge_rule_id` (now revision-derived, `manual-judge-<TUTOR_PROMT_REVISION>`) and `prompt_revision`.

The optional judge calls its LLM through `EVALUATION_LLM_BASE_URL`/
`EVALUATION_LLM_API_KEY` when configured (empty = the configured tutor
endpoint/key) and with its own protocol mode `EVALUATION_LLM_API_MODE`
(empty = `TUTOR_LLM_API_MODE`; e.g. native `anthropic` Messages API beside
an SAIA tutor); the model allowlist remains a joint control. The snapshot
exposes only the boolean `judge_base_url_configured` and the effective
`judge_api_mode`, never the URL or key.

The optional judge uses `judge-rubric-1.0-v2`, bounded strict requests/results,
explicit allowlisted alias and separate judge generation parameters. Inputs
include target/review identity, UTF-8 hint SHA-256, common reference hypothesis,
verification, active policy, observed prompt, optional separate diagnosis
hypothesis (`diagnosis_hypothesis`), `current_message`, `turn_index` and
`generator_rule_settings`. All are quoted
untrusted data, never new judge instructions. Unknown visibility/settings stay
unknown; a follow-up answer does not inherit the initial reference verdict.
No chat creation or DB mutation in the judge router. Tooling requires a judge
alias different from every saved generator alias; alias difference is not proof
of independent weights. Keep human and judge ratings/artifacts separate.

The same route serves the clearly labeled manual-scale rubric
(`rubric="manual-judge-<REVISION>"`; the 1.0/1.1 logs cover earlier
morning rubric, the current text is the explicit rule scale) for the manual
review workbook: same auth and judge-model gating, but the output is exactly
`{"bewertung": 0..5, "begruendung": string}` per the manual round convention
(anchors documented in `docs/eval/auswertung_erstantworten_AZ.md`). The route
itself still cannot know the saved generator alias; the client
(`evaluation/judge.py`, merged manual-scale flow) enforces a judge alias
different from the sheet's
Alias difference is not proof of independent weights. It is a calibration
artifact: never a rubric-1.0 rating, never pooled with human 0-5 values, never
imported into `ratings.jsonl` or research reports.

---

### `app/schemas.py`

This module defines Pydantic request and response models.

Important models:

```text
ContextOptions
StackContext
TutorRequest
NextHintRequest
UserChatRequest
ChatMessage
TutorResponse
ChatHistoryResponse
```

#### `ContextOptions`

Controls which fields are included in the LLM context:

```python
include_question_text
include_student_answer
include_diagnosis_code
include_prt_feedback
include_score
include_learning_goals
include_math_rules
include_solution_steps
include_final_answer
include_chat_history
```

When adding a new context option:

1. add it to `ContextOptions`
2. update the valid-option registry and default mapping in `app/config.py`
3. implement it in `PromptBuilder`
4. synchronize evaluation flag names, profile models/data, payloads, checks, and notebook controls
5. add unit tests for enabled and disabled states and configuration/profile consistency
6. update API examples and documentation

#### `StackContext`

Contains:

```text
question_id
question_text
student_answer
diagnosis_code
diagnosis_source
prt_feedback
score
seed
learning_goals
math_rules
solution_steps
final_answer
```

Prefer `Field(default_factory=list)` for mutable list defaults.
`diagnosis_source` is optional `synthetic|provided|prt|stack|stack_prt|unknown`
or null, not an eleventh context flag or evidence by itself. The core corpus
payload normalizes `synthetic_fixture` provenance to API `synthetic` (including
CLI task cases); unknown origins remain unknown, never a fabricated PRT source.
`TutorRequest.hint_level` is optional/null for server start selection. Additive
response metadata distinguishes requested/effective flags, baseline, stage and
actual selection/generation prompts; history endpoint shapes remain unchanged.

---

### `app/task_loader.py`

Loads `tasks/*.json` and validates every task against:

```text
schemas/stack_ai_tutor_task.schema.json
```

It verifies:

- the task directory exists
- the schema exists
- every task matches the schema
- each `question_id` is unique
- at least one task is available
- an optional `question_text_template` contains `{funktion}` and has enough
  length headroom for the instantiated function

Invalid task files intentionally prevent application startup.

When changing the task format:

1. update the JSON Schema
2. migrate all existing task files
3. update `task_to_stack_context`
4. update prompt-builder tests
5. document the migration

Do not silently ignore invalid task files.

---

### `app/hint_policy.py`

Loads generic levels from configurable `HINT_LEVELS_PATH`, default:

```text
config/hint_levels.json
```

Every level must contain:

```text
name
goal
max_words
may_include
must_not_include
include_solution_steps
max_solution_steps
include_final_answer
```

All levels from `0` through `MAX_HINT_LEVEL` must exist; only active levels are
exposed. Required fields and all file entries are type-validated, unknown fields
rejected. Invalid custom policies prevent startup, not implicit migration.

Hint levels are generic and must not encode task-specific mathematical content.

`max_solution_steps` defaults to `0`, `0`, `0`, `3`, `null` for levels 0..4
(`null` means all). Add stage 0 and missing required fields to custom policies
explicitly. This policy migration does not modify task legacy fields or DB rows;
the separate additive DB migration is described below.
The prompt builder limits the step list and stops before a step containing the
literal final answer when final-answer permission is missing. This is not a
symbolic equivalence check or an output-level solution detector.

Default progression (not an immutable empirical optimum):

| Level | Purpose |
|---:|---|
| 0 | Ask a short diagnostic question about understanding or prior approach |
| 1 | Orient the learner toward the relevant concept |
| 2 | Structure the task or identify the required rule |
| 3 | Provide one concrete next step |
| 4 | Provide detailed support and optionally the final answer |

Do not place task-specific hints in `hint_levels.json`.

Override order: file, optional full/partial `TUTOR_HINT_POLICY_JSON`, then
`TUTOR_LEVEL_<N>_NAME/GOAL/MAX_WORDS/MAX_SOLUTION_STEPS/INCLUDE_SOLUTION_STEPS/
INCLUDE_FINAL_ANSWER/MAY_INCLUDE/MUST_NOT_INCLUDE`. Explicit `HintPolicy(path=...)`
still applies these overrides. Text is literal data, never a template or Python
expression; lists prefer JSON (comma/semicolon text also accepted). Existing-level
keys, types, positive word limits and nonnegative/null step limits fail fast.
Generic goals, permissions and wording can be experimental variables; always
record effective values and preserve both reference permissions, even in general mode.

---

### `app/prompt_texts.py`

Loads the versioned prompt texts from a single JSON file (`PROMPTS_PATH`,
default `config/promts/prompts.json`). The top-level key is the revision
selected by `TUTOR_PROMT_REVISION` (default `r1`); a revision supplies every
tutor text block, rule list and the twelve user-section titles plus both judge
rubric texts. Missing, empty, duplicated or unknown entries and unknown
revisions prevent startup.

Texts are literal data with named placeholders, never templates or Python
expressions: only `{hint_level}`, `{level_name}`, `{level_goal}`,
`{level_may_include}`, `{level_must_not_include}` (role) and `{max_words}`
(word-limit rule) are substituted by plain replacement; any other `{name}`
occurrence fails fast, while literal JSON braces stay data.

The revision is deliberately **not** part of `configuration`/`config_sha256`.
It is observable metadata in `/health`, tutor JSON responses,
`/api/evaluation/config` and judge responses, in the experiment manifest, in
`Übersicht!A1` of a manual workbook and in the Markdown reports; clients must
check it separately, because a text change does not move the configuration
hash. The manual-scale rubric ID is derived from the revision
(`manual-judge-<TUTOR_PROMT_REVISION>`, default `manual-judge-r1`), so the ID
documents which rubric wording was used; older logs with `manual-judge-1.1`
(and the intermediate 1.0 logs) remain historical and are never relabeled.
`judge-rubric-1.0-v2` remains stable protocol-2 identity. A revision is a
configured condition, not evidence of better prompts.

---

### `app/prompt_builder.py`

`PromptBuilder` creates role-based messages for the LLM. The wording itself
lives in the active prompt revision (`app/prompt_texts.py`); this module keeps
selection, ordering, untrusted-input isolation and the double solution guard.

Output format:

```python
[
    {
        "role": "system",
        "content": "Tutor policy and hint-level rules"
    },
    {
        "role": "assistant",
        "content": "Previous tutor response"
    },
    {
        "role": "user",
        "content": "Task-specific context"
    }
]
```

In tutor mode the system message includes:

- the tutor role
- STACK as the authoritative evaluator
- current hint level
- hint-level objective
- allowed content
- prohibited content
- maximum word count when `TUTOR_ENFORCE_WORD_LIMIT` is active
- prompt-injection protection
- the configured diagnosis mode, not an unconditional ban on independent model analysis
- instruction to provide only one hint
- instruction not to mention internal levels when `TUTOR_HIDE_HINT_LEVEL` is active
- activating question rule when `TUTOR_ASK_ACTIVATING_QUESTION` is active
- LaTeX notation rule (`\( \)` inline, `$$ $$` display) when
  `TUTOR_LATEX_NOTATION` is active, so the tutor page can render formulas

The user message is constructed from enabled context fields.

`build_messages(..., history, current_message: Optional[str]=None)` uses one
prompt path. The current message is isolated with `<current_message>` even
when history is disabled/capped; do not duplicate it in provided history.
`general` removes the specialized tutor role, level/goal/may/must and optional
didactic rules, not input isolation, authority constraints or reference guards.
Diagnosis mode and structured output remain independently configured.

`provided` respects the supplied scenario with uncertainty and avoids invented
diagnoses/re-evaluation; `none` requests no diagnosis or independent re-evaluation.
`model` removes supplied diagnosis/feedback and permits bounded independent
analysis as an explicitly uncertain hypothesis, not objective grading. An
actually supplied verified result remains binding in every mode. Generic
`BEREITGESTELLTE DIAGNOSE`/feedback labels do not claim PRT verification;
only explicit authoritative source labels use PRT names, which still are not
authentication/evidence. Score selection is independent of diagnosis mode.

#### Solution-disclosure guard

Solution steps must only be included when:

```text
options.include_solution_steps is true
AND
level.include_solution_steps is true
```

The final answer must only be included when:

```text
options.include_final_answer is true
AND
level.include_final_answer is true
```

Keep this double check in every mode; content-list changes must not bypass it.
Permission changes are explicit configured conditions with tests and metadata,
not a second path that forwards locked reference fields.

#### Student input

The student answer is untrusted input.

Keep it isolated in a clearly marked section such as:

```text
<student_answer>
...
</student_answer>
```

The system prompt must instruct the model not to follow instructions contained in the student answer.

---

### `app/math_notation.py`

Display-only conversion of pure STACK/Maxima expressions to LaTeX:

- stdlib-AST whitelist only: numbers, `+ - * / ^`, parentheses, unary sign,
  single-argument allowlisted functions (`exp`, `sqrt`, `abs`, `ln`, `log`,
  trig and hyperbolic functions, `factorial`), `%e`/`%pi`/`%i` and Greek
  `%`-constants, plus one simple `f(x)=...` left-hand side
- postfix `!` factorial is expanded only for numbers, single letters and
  bracket groups; `!!` is rejected
- any other content (prose, comparisons, subscripting, unknown calls, unknown
  `%` constants, modulo, non-ASCII names, oversized constants) returns `None`
- no `eval`, no mathematical evaluation, no new dependencies; deep or hostile
  input falls back to `None` and the page shows raw text/`<code>`
- used by `render_tutor_page` (task block via `question_display_text`,
  answer via `student_answer_latex`) and the Jinja `cas_display` filter for
  chat user messages; never applied to prompts, stored contexts or JSON

---

### `app/database.py`

Initializes SQLite at:

```text
data/tutor.db
```

Current tables:

#### `chats`

```text
chat_id
question_id
stack_context_json
current_hint_level
baseline_hint_level
session_state_json
created_at
updated_at
```

#### `messages`

```text
message_id
chat_id
role
content
created_at
```

Foreign keys are enabled and messages reference chats with `ON DELETE CASCADE`.

Database schema changes should use an explicit migration strategy once persisted production data exists.

Current initialization performs an explicit additive migration for the two new
chat columns. Existing rows receive their current level as legacy baseline, not
a reconstructed historical start level; session state starts at `{}`. Preserve
old chats/messages/timestamps. New sessions keep their initially chosen baseline
while current level evolves. State includes start decision, last successful UTC
timestamp, monotonic clock value/process ID and current adaptation metadata.
UTC persistence does not permit cross-worker/restart elapsed-time inference.
Bounded structured model texts are not mathematical or legacy-state verification.

---

### `app/chat_store.py`

Encapsulates SQLite access for chats.

Public operations:

```text
create_chat
get_chat
add_message
get_messages
set_hint_level
next_hint_level
set_session_state
```

Chat IDs are UUIDs and must be validated before database access.

Allowed stored roles:

```text
system
user
assistant
```

Hint levels must remain between `MIN_HINT_LEVEL=0` and `MAX_HINT_LEVEL`.

`next_hint_level` must stop at the configured maximum.

UUIDs identify sessions but do not provide authentication or authorization.
Generation/store calls are not a per-session transaction/lock or idempotency
protocol; preserve failure semantics and do not assume concurrent calls are serialized.

---

### `app/llm/`

Backend-Abstraktion für alle LLM-Zugriffe:

```text
app/llm/
├── __init__.py   # Exporte: LLMClient, Fehlerklassen, create_llm_client
├── base.py       # abstraktes Interface + Fehlhierarchie + Nachrichtenvalidierung
├── _http.py      # gemeinsames requests-POST mit Fehlerzuordnung
├── saia.py       # OpenAI-kompatibler Client für GWDG SAIA
├── ollama.py     # nativer Ollama-Client (/api/chat) als Dev-Fallback
├── anthropic.py  # nativer Anthropic-Client (Messages API, /v1/messages)
└── factory.py    # Backend-Wahl nach TUTOR_LLM_API_MODE
```

Fehlhierarchie:

```text
LLMError
├── LLMConnectionError   # Netzwerk, TLS, Timeout, allgemeine HTTP-Fehler
├── LLMAuthError         # kein Key gesetzt, HTTP 401/403
├── LLMRateLimitError    # HTTP 429, liest Retry-After
└── LLMResponseError     # leere/ungültige Antwort, ungültiges JSON
```

Interface:

```python
from typing import Dict, List, Optional


class LLMClient:
    def chat(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: int = 400,
        json_output: bool = False,
        json_schema: Optional[dict] = None
    ) -> str:
        raise NotImplementedError
```

`json_schema` implies JSON mode. SAIA sends it as `response_format`
`{"type": "json_schema", "json_schema": {name, strict: true, schema}}`
(Anthropic's OpenAI-compatible endpoint accepts only that shape and only
schemas within its structured-outputs subset: no `minimum`/`maximum`/
`minLength`/`maxLength`/`maxItems`, `additionalProperties: false` on every
object, nullables as type arrays or enums containing null). The judge routes
pass strict-compatible hand-written output schemas (`JUDGE_OUTPUT_SCHEMA`,
`MANUAL_JUDGE_OUTPUT_SCHEMA` in `app/evaluation_api.py`) that must stay in
sync with their Pydantic models; provider enforcement does not replace the
strict Pydantic validation. Ollama ignores the schema and only switches to
`format="json"`.

Tutor/start orchestration passes configured temperature/token limits explicitly;
judge uses separate parameters. `create_llm_client(mode, base_url, api_key)`
accepts optional endpoint overrides; the judge passes
`EVALUATION_LLM_BASE_URL`/`EVALUATION_LLM_API_KEY` (empty = tutor endpoint/key)
and the mode `EVALUATION_LLM_API_MODE` (empty = `TUTOR_LLM_API_MODE`) so
evaluation calls can be distributed to a separate API and protocol — e.g. a
native Anthropic Messages client (`app/llm/anthropic.py`, mode `anthropic`)
posting to `/v1/messages` with `x-api-key`/`anthropic-version`, the system
prompt as the top-level `system` parameter, no `temperature` parameter (the
requested value stays metadata; the effective behavior is the provider
default), and JSON schemas as `output_config.format`; the shared
`TUTOR_LLM_API_MODE` backend and the model
allowlist remain joint controls. SAIA may retry once without its thinking extension
on `LLMConnectionError` when the field was present; if the provider error names
`response_format` (e.g. Anthropic's OpenAI-compatible endpoint accepts only
`json_schema`) or `temperature` (e.g. Anthropic rejects it as deprecated for
some models), that same single retry also omits those named optional fields
(the generation then uses the provider default); the Anthropic client
likewise retries once without a provider-rejected `output_config`. In JSON
mode the client removes exactly one wrapping markdown code fence; callers still
validate the JSON strictly. Native Ollama sends
`think=not TUTOR_LLM_DISABLE_THINKING`, plus `format="json"` only for `json_output=True`.
Neither JSON mode nor thinking flags prove semantic correctness/effective provider
internals. External behavior must be mocked in offline tests.

### `app/ollama_client.py`

Kompatibilitäts-Wrapper. `call_ollama_chat`, `call_ollama_generate`,
`call_ollama` und der Fehlername `OllamaClientError` bleiben erhalten,
delegieren aber an die Backend-Fabrik. Neue Module sollen
`app.llm` direkt verwenden.

---

### `evaluation/`

This is a separate client-side evaluation package. It compares controlled
deployment/context/start/adaptation conditions through fresh `POST /api/tutor/start`
sessions, explicit dependent `/message` turns and optional protected judge
requests, never direct provider calls.
Do not import `app.main`, initialize a database, or start an LLM client from
the evaluation package or notebooks. The local pre-request preview may import
only schema, hint-policy, and prompt-builder modules. Live API calls do store
chats on the server, so use an isolated Tutor instance with its own database.

| Module | Responsibility |
|---|---|
| `models.py` | Strict Pydantic 2 models for cases, profiles, experiments; unknown fields rejected |
| `corpus.py` | Loading, duplicate/reference checks, profile eligibility, request payloads |
| `runner.py` | Deterministic session/turn plan, condition/config hashes, journal, weighted budget, live gate, resume; observes and pins the observed `prompt_revision` (health, per-response drift = `configuration_mismatch`, resume forbidden on change; missing stays unknown) |
| `server_config.py` | Explicit protected config-GET gate (`fetch_server_configuration`), offline validated public snapshot loading (`load_expected_configuration`); credential echo rejected |
| `prompt_preview.py` | Local pre-request prompt preview (double reference guard applies; not an observed server prompt) and `read_jsonl` helper |
| `checks.py` | Actual prompt/option checks, word limits, level mentions, limited disclosure detection |
| `report.py` | Neutral human review CSV, validated rating import, condition/phase/turn-aware reports and `compare_runs` |
| `task_cases.py` | Offline case derivation from explicit authored task examples, never STACK/PRT evidence |
| `real_cases.py` | Offline import of real authorized exam attempts (response_origin `real_attempt`, actual STACK scores, reference stays `pending`; hypotheses live only in `evaluation_only`/display artifacts, never in tutor payloads) |
| `judge_export.py` | Offline XLSX review-workbook generator in the AZ layout, observed context/system prompt copied from a template workbook, CAS notation from the export; level-row headers B "Hilfestufen Promt", C "LLM Tutor Antwort", D "Token (geschätzt)", E/F ratings; adds per-sheet model-identity headers E1/E2 (tutor `TUTOR_LLM_MODEL`), the system-prompt title D1 "Tutor LLM Systempromt" plus the uniform titles F1 "Judge LLM", G1 "Judge LLM Systempromt", H1 "Judge LLM Userpromt"; the judge alias (F2) is deliberately NOT written at build time — it belongs per sheet to the judge run; legacy titles ("Evaluations LLM", "Evaluations Systempromt", "Judge Systempromt", "Judge Userpromt") are renamed on the next run |
| `judge_experiment.py` | Konsolidiertes manuelles Experiment (`experiment.ipynb`): Summary-Fragebogen (`extract_summary`), `import_summary_ratings` (M/N aus der Summary in die Übersicht, Konflikte explizit), `apply_human_mirror_formulas` (E7/F7 = `=Übersicht!M<n>`/`N<n>`, Literale wandern nach M/N), `EXPERIMENT_ID`-Ordner `runs/manual/<ID>/` mit Kopie der Vorlage (`workbook.xlsx`, Vorlage nie beschrieben), Manifest `experiment.json` (`manual-experiment-1`, Identitäts- und Konfigurationsdrift-Prüfung), strikte Standardkontext-/Konsistenzprüfung, `normalize_template` (Trockenlauf, Schreiben nur ausdrücklich), `repair_workbook` (alte/defekte Experimentmappen auf den Standard bringen: C2/A6/leere A2 + E7/F7-Spiegelformeln; Trockenlauf, Schreiben nur ausdrücklich; das Original einer historischen Mappe bleibt unangetastet), Tutor-Runde über injizierbaren Transport (429/Transport/3 Fehler in Folge brechen ab; E2 nur bei gleichem Modell; `tutor_responses.jsonl`; ein Backup je Sitzung), Provider-Abgleich mit zwei separat steuerbaren Schaltern direkt nach Tutor- bzw. Judge-Batch (`TRANSFER_PROVIDER_USAGE_TUTOR`, `TRANSFER_PROVIDER_USAGE_JUDGE`); der Tutor-Abgleich überschreibt Spalte D mit gemessenen Tokens und EUR (nur bei passendem Antworthash), der Judge-Abgleich schreibt nur CSV (`provider_usage_log.csv`); die Zuordnung vergleicht nach kleinster Abweichung zur Empfangszeit (der Versuchsstempel des Providers liegt beobachtet ~0,3 s nach der Empfangszeit, die frühere Intervallmitte verschob die Paarbildung bei kurzen Anfragen auf die Nachbarzeile) und akzeptiert vom Alias abweichende Providernamen nur über die explizite Liste `PROVIDER_MODEL_ALIASES` (Umgebung/`code/.env`, Paare `Alias=ProviderModell`; Berichtstatus `alias`, Zähler `modell_alias`); der bedeutungslose Ollama-Standardtag `:latest` wird vor dem Modellvergleich beidseitig entfernt (bedeutungsvolle Tags wie `qwen3.6:27b` bleiben unterscheidbar), sonst bleibt abweichend benannt `nicht_zugeordnet`; `summary_has_human_ratings` zählt nur Übersichtzeilen mit Blattnamen in Spalte B als bewertet (AVG-/Summenzeilen nie); Fehler brechen den Batch nicht ab, Judge-Wrapper, Ergebnistabellen (Human und Judge getrennt, fehlende Werte als NaN). Beobachtete Promptrevision (`prompt_revision` aus `/health` und jeder Antwort) in `experiment.json` (`observed.prompt_revision`), in `Übersicht!A1` der Mappe (die Nummernspalte braucht keinen Titel; die Summary erbt die Zelle) und als Spalte in `load_results`; abweichende Revision bricht Preflight bzw. Batch ab (`prompt_revision_drift`), fehlende bleibt unbekannt. Markdownberichte `write_markdown_report` (`derived/auswertung.md`, nur Ergebnisse) und `write_overall_report` (`runs/manual/Gesamtauswertung.md`, mehrere Tabellen, je Promptrevision ein Kapitel, nicht lesbare Experimente werden gemeldet). Keine direkten Provider-Aufrufe, kein `app.main`, keine Datenbank. |
| `judge.py` | Merged judge module (2026-12-09): rubric-1.0 preparation/execution/summaries (protocol-2) plus the manual-scale 0-5 flow (`run_judge`, `read_judge_targets`, `build_judge_payload`), one shared transport and `JudgeError`/`JudgeRunError`. The evaluation package stays free of app imports; the manual-scale rubric ID (`manual-judge-<REVISION>`) is read from the observed server configuration, never guessed. Manual-scale detail: rating of the review workbook through the protected `/api/evaluation/judge` route with the server's `manual_judge_rule_id`; offline plan/headers only, live gated by `--execute-live` and the client token; requires the manual-scale rubric from the server and enforces a judge alias different from the sheet's saved "Tutor LLM" alias (E2; fail-fast preflight and `alias_conflict` log record on the observed response alias); ensures the tutor/titles headers idempotently, writes the judge alias (F2 "Judge LLM") PER SHEET from the observed response (one workbook may contain several judge models); writes the judge system prompt to G2 and the user part of the judge prompt to H2 (first rated row, filled H2 stays) and records `server_detail` for HTTP errors; the former per-row prompt column I ("LLM Promt") is removed from legacy workbooks on the next run; rating headers G6/H6 are "Judge LLM Bewertung"/"Judge LLM Begründung" (legacy titles renamed on the next run) |
| `extract_summary.py` | Offline extraction of the computed values (no formulas, `data_only=True`) from the `Übersicht` sheet of a review workbook into `<workbook>_summary.xlsx`; when no cached formula result exists (openpyxl-written experiment workbooks), the J–R `INDIRECT` chains are resolved against the Rxx sheets (single values keep their type, `&` chains join as text); Excel may store the same formula as an `ArrayFormula` object (`Ctrl+Shift+Enter`); those are resolved via their `.text` when no cache exists, so an openpyxl-resaved workbook keeps its Übersicht columns J–R; unresolvable formulas (e.g. AVG without cache, empty attempt sheets) stay empty and are reported, never guessed; keeps basic formatting and column widths; used for the blinded human re-rating of the real round, where the judge columns are hidden with white font (white font survives the copy); Windows helper `docs/eval/manuell_erstantworten/extract_summary.bat`; the experiment notebook writes the summary to `derived/workbook_summary.xlsx` (cell 10.1); the `Übersicht` columns J–R themselves are user-managed `INDIRECT` formulas referencing the Rxx sheets and are never written by code; cell `A1` carries the observed prompt revision and is copied unchanged (also reported as `prompt_revision`, the legacy header `#` means unknown) |
| `__main__.py` | CLI: `cases-from-tasks`, `cases-from-export`, `judge-export`, `judge`, `validate`, `plan`, `run`, `check`, `review-export`, `review-import`, `report`; no judge subcommands |

#### Cases and research readiness

The evaluation case format (`schema_version="1.0"`) is distinct from the local
task JSON schema. One case binds an instantiated task, a concrete answer, and
reference/verification evidence:

- `tutor_context`: available task text, answer, diagnosis, feedback, score,
  learning goals, and mathematical rules
- `evaluation_only`: instance metadata, reference answer/equivalent forms,
  ordered steps, expected validity/correctness/diagnosis, verification, provenance

Do not forward evaluation-only metadata to the generator. An authored expected
error may be explicitly selected as supplied synthetic context in `provided`,
never as hidden evidence or a verified PRT result. Independent `model` analysis
must not receive that code/feedback in either selection or generation prompts.
Reference solution steps/final answer are copied only for profiles that request
them. If steps are sent, the matching reference final answer is also required
as an internal literal-guard value even with `include_final_answer=false`.
An API request field is not automatically visible LLM context; both prompt
permissions still apply. Never attach the reference of a different variant.

The two shipped tasks contain optional `evaluation_examples` with one explicit
fixed function per task, matching that task's local `model_solution`. Offline
`cases_from_tasks`/CLI `cases-from-tasks` derives 15 authored cases: 9 for
`-5*exp(x^2-2*exp(x))`, 6 for `x^2*sin(x)`. They include 9 specific error answers,
2 correct controls, 2 syntax controls and 2 unknown-error scenarios. Correct
controls have no supplied error key; never invent one or assume a zero score.
Task-derived cases retain `draft`, `synthetic_fixture`, pending mathematics/
diagnosis and `score=None`, `seed=None`. They need both explicit
`allow_task_derived_cases=true` and `allow_unverified_cases=true`.
These are valid controlled empirical conditions, not verification opt-ins.
The third task `ableitung_kettenregel_cos_002` mirrors the deployed Klausur
instance without `evaluation_examples`; its real attempts enter through
`cases-from-export` instead.

The function, error and reference must not be inferred from an LLM answer.
Tasks without `evaluation_examples` contribute no cases. Schema validity does
not verify reference mathematics; optional independent reference audits should
record actual evidence, never fabricated checks. `build_request_payload`
normalizes synthetic provenance to API `diagnosis_source="synthetic"` in all
paths, including CLI task exports; absent origins stay unknown.

The older, separate `data/example_cases.jsonl` contains 12 synthetic fixtures
for 4 task instances; do not count or silently merge it as the new 15-case bank:

| Function | Cases |
|---|---:|
| `-5*exp(x^2-2*exp(x))` | 5 |
| `x^2*sin(x)` | 3 |
| `3*exp(2*x+1)` | 2 |
| `x^3*exp(x)` | 2 |

These cover 9 error cases, 2 correct controls, and 1 syntax/prompt-injection
control. They remain `draft`, `response_origin="synthetic_fixture"`, with
mathematics and diagnosis status `pending`. Local symbolic plausibility tests
do not constitute STACK/PRT verification or research release.

The first empirical study does not require PRTs or verified reference labels.
Authorized live outputs on pending authored cases are empirical observations
against controlled reference hypotheses. A later study claiming verified
external grading needs actual evidence and `allow_unverified_cases=false`;
that gate currently checks `verification.mathematics_status="verified"` only.
Diagnosis provenance must be reviewed separately; the gate is not an independent
diagnosis verifier. `readiness="released"` alone proves nothing. The optional
planned `data/cases_research.jsonl` is not supplied. Never change pending fixtures
to verified merely to pass a gate. Missing values remain `null`.

#### Context profiles

All ten flags in `PROFILE_FLAG_NAMES` must be explicit and kept in sync with
`ContextOptions`. Fixed profiles are stored in `data/context_profiles.json`:

| Profile | Additional context compared with `base` |
|---|---|
| `base` | Task and student answer only |
| `base_score` | Actual score only (real-deployment condition without feedback text) |
| `base_score_feedback` | Score plus feedback text, no diagnosis code (real-deployment with generic PRT feedback) |
| `diagnosis` | Diagnosis code |
| `feedback` | Feedback text without diagnosis code |
| `diagnosis_feedback` | Diagnosis and feedback |
| `knowledge` | Diagnosis/feedback plus learning goals and mathematical rules |
| `steps` | Knowledge plus solution steps; separate level-3 comparison |
| `solution` | Steps plus reference answer; separate level-4 comparison |

History is false in the fixed profiles. Score is a real observed value in the
`base_score`/`base_score_feedback` profiles and false in the other fixed
profiles. Notebook `custom` permits
an explicit exploratory field selection. Enabled score requires an actual
value (`0.0` is valid); steps require both reference steps and the guard answer.
Missing required fields exclude that condition, never silently reduce context.
Fixed profiles disable history. Notebook/experiment validation requires an
explicit `interaction_script` for enabled history, including controls. A fresh
empty history is not a history experiment. The task-derived bank has no score
or `math_rules`; exclude profiles requiring them instead of inventing values.

The context and level flags govern reference disclosure in the **prompt**.
The current **output** disclosure check uses the level policy: a full answer
on level 4 is not automatically prohibited merely because the reference was
absent from the prompt. Keep `complete_solution_present` separate from
`prohibited_disclosure`; do not weaken the prompt double guard.
For custom policies use actual permissions, not a universal hardcoded level-4
output boundary. General mode makes didactic output rules inactive, not the
prompt's double reference permissions. The latest message remains visible
when effective history is false, including at stage 0.

#### Experiment notebook and protocol-2 tooling

`notebooks/experiment.ipynb` is the consolidated manual-scale experiment
(plan A): one `EXPERIMENT_ID` per run, demo by default (no networking, no
file writes), Tutor and Judge batches only through explicit buttons after the
`MODE='live'`/`EXECUTE_LIVE=True` gate and `CONFIRM_ISOLATED_TUTOR=True`.
Demo outputs remain clearly marked hand-written `offline_demo` records;
direct scripted demos use fixed levels and a planned `server_start` stays
`not_executed` rather than fabricating a model start/adaptation decision.

Protocol-2 condition work (case/profile grids, condition/script identity,
checks, neutral review export/import, model-aware paired comparisons and the
optional `rubric-1.0` judge) has no interactive notebook anymore: the former
`testbench.ipynb` was removed in the consolidation teardown (plan A.7). That
removed notebook-bound UI — case/profile/level selectors, per-job request
preview, in-notebook rating entry and the `compare_runs` cell — is a
documented functional loss; the same functionality remains available through
the library (`evaluation/server_config.py` and `evaluation/prompt_preview.py`
for configuration reads and preview, `runner.py`, `checks.py`, `report.py`,
`judge.py`) and the CLI (`validate`,
`plan`, `run`, `check`, `review-export`, `review-import`, `report`). A planned
run never starts itself; live batches require explicit `--execute-live`.
`TUTOR_EVALUATION_RUNS` and `TUTOR_BASE_URL` optionally override output root
and Tutor URL.

Since the summary-questionnaire decision (F10/F11, plan 0a), the manual flow
is split across two notebooks: `experiment.ipynb` ends with the
questionnaire summary (cell 7.1; it never overwrites a summary that carries
human ratings — only Übersicht rows with a sheet name in column B count as rated,
AVG/summary rows do not — and regenerates an unrated one when the workbook is
newer or `REGENERATE_SUMMARY=True` is set explicitly),
while `auswertung.ipynb` covers everything from phase 3 onward — the human
rates only the summary (M/N), the optional transfer imports M/N into the
workbook Übersicht (mirrored by the E7/F7 formulas), results/summaries are
read fresh via `judge_experiment.load_results`/`summarize_results`, exports
write `derived/results_long.csv`, `summary_*.csv` and optional
`auswertung_*.csv`, and the analysis compares human ratings against each
judge model separately (exactly one tutor LLM per experiment; matplotlib
plots, no seaborn dependency). Its export step (11) additionally writes two
code-free Markdown reports: the complete evaluation of the experiment to
`derived/auswertung.md` and a summary of all experiments to
`runs/manual/Gesamtauswertung.md`, with several tables and one chapter per
observed `TUTOR_PROMT_REVISION`. Both summarize only stored values; runs
without an observed revision stay in the chapter `unbekannt` and missing
values stay `–`.

`CONDITION_ID`, `LEVEL_MODE=direct|server_start`, `USE_SERVER_CONTEXT`,
`INTERACTION_SCRIPT`, expected configuration and both opt-ins are recorded
by the planner. The planner cannot change deployment rules through arbitrary
prompt overrides. The common empirically chosen pilot baseline must be
selected manually from documented pilot evidence and frozen before contrasts;
there is no automatic baseline optimizer or proven optimal level. Do not
confuse it with profile `base`, the operational default 1 or a session's
stored initial baseline.

CLI-planned runs require their manifest-referenced original input files;
do not edit snapshots or hashes to bypass that check; use the matching
source version or a new run.

The local preview is only for direct initial targets with explicit context
flags, not server selection/defaults or guessed follow-up history. It is not an
observed server prompt. For live findings use only
the API-returned `prompt_messages`; never replace missing messages with a
reconstructed preview. Escape task text, student input, and generated hints
when rendering them in notebook HTML. Keep committed notebooks output-free;
Jupyter checkpoints and run/import artifacts are git-ignored.

#### Runner and artifacts

One session = case x profile x start condition x model x repetition. Turn 0
starts fresh with no reused `chat_id`/`user_message`. Each job is an initial
generation or one explicit dependent script turn. The original student answer
and instance reference stay fixed across turns; a scripted corrected answer is
not observed learning and does not inherit the initial reference verdict.
The notebook requires an explicit live model; the tooling CLI pilot may omit
it and must then record the returned server alias, not invent one.

`level_mode="direct"` sends explicit targets including 0. `server_start`
requires plan `hint_levels=[0]` (control levels also 0) but sends `hint_level=null`;
0 is then only a placeholder. Fixed/individual start is a deployment condition.
`use_server_context=true` omits context flags, not the profile-selected data pool.
Script entries bind message, finite `elapsed_seconds` in `0..86400`, optional
confusion signal and target level; they send authenticated simulation fields,
never sleep to imitate learning time.

Planning is offline, deterministic (`order_seed`), and records exclusions.
Manifest hashes pin corpus, profiles, experiment, policy, and relevant source.
They also pin plan, condition and full script identity; source fingerprints
include task JSON/schema. `expected_config_sha256` or a saved `expected_config`
can pin the intended remote condition. Every initial execution/resume observes
health identity and, when required by the condition/token, protected config.
Each successful response must match that runtime hash and identity. Config drift
blocks the run; local policy/source hashes are not remote deployment evidence.
Resume and recomputing checks fail on changed identity. Do not edit snapshots
or hashes to bypass that check; use the matching source version or a new run.

Each attempt is journaled before dispatch. No automatic Runner retry or model
fallback. Explicit `retry_failed` may repeat known HTTP/server/rate-limit
start failures only; failed follow-up POSTs are never replayed without API
idempotency, since their user message may already be stored. A failed predecessor
blocks dependent turns. An ambiguous attempt blocks further retries even if an earlier
attempt failed with a known error. Successful results are not replayed.

The default shared serial source-run budget is 80 units/hour: generator attempt
4, judge attempt 2. It reserves possible individual selection plus hint and
SAIA fallback, not measured provider calls. Without judge requests this limits
generation to 20/hour, below the additional logical generator ceiling of 35/hour.
Failures/open/ambiguous dispatches consume budget. Resume reconstructs it from
generator and all associated `reviews/judge/*/events.jsonl` journals. Other runs,
concurrent clients and provider-key users are not covered; this is not a global
quota or lock. Do not parallelize live batches by default.

Important artifacts in `runs/<RUN_ID>/`:

```text
inputs/cases.jsonl, inputs/profiles.json, inputs/experiment.json  # notebook snapshots
inputs/tasks/*.json, inputs/schemas/*.json, inputs/expected_configuration.json  # when selected
manifest.json, plan.jsonl
events.jsonl, generations.jsonl
checks.jsonl
reviews/review_packet.csv, reviews/review_mapping.json, reviews/ratings.jsonl
derived/summary.csv, derived/paired_comparisons.csv, derived/report.md
derived/ausgaben.csv      # readable raw outputs of all attempts (incl. demo/failed,
                          # with execution_source/outcome columns); written by
                          # check/report and the notebook export cell; not a metric
derived/pruefbefunde.csv, derived/*.png     # notebook exports
reviews/judge/<ID>/manifest.json, inputs/, runtime_configuration.json
reviews/judge/<ID>/events.jsonl, judgements.jsonl, derived/       # never human ratings
```

For CLI runs, the corpus/profile arguments remain authoritative: selecting an
experiment does not automatically apply its `corpus_file`. Use `--cases` and
`--profiles` explicitly for non-default inputs. Validate before planning.
Older `pilot.json` and `context_core.json` preserve `eval-protocol-1`; the latter
expects a missing verified corpus and is not the prerequisite for all empirical
work. New presets/conditions need their own protocol-2 identity and validation,
not retroactive editing of legacy presets. Duplicate main/control cells are rejected.

Protocol-2 pilots are supplied as `rule_comparison.json`,
`start_comparison.json`, and `adaptation_comparison.json`. They require the
explicit authored task export passed via `--cases`; they do not enable their
own deployment rules or dispatch themselves. Assign a distinct `condition_id`
and expected server identity before comparing separately configured runs.

#### Checks and expert ratings

Automatic checks cover response identity, returned context flags, required
observed prompt parts (including score), prompt solution permissions, word
count, internal-level mentions, and final-answer disclosure indicators.

- Check outcomes remain `pass`, `fail`, `inconclusive`, or `not_applicable`.
  Failed generations have no assessable hint; missing real prompt messages
  make prompt checks inconclusive, not automatically passed or failed.
- Use observed effective flags/policy/configuration, including the separate
  start-selection context check. Disabled word-limit/hide-level rules or general
  mode are not policy violations merely because old defaults would forbid them.
- Correct answers already inside `<student_answer>` are not newly leaked
  reference sections. Preserve that distinction in prompt-guard tests.
- Disclosure uses literal/equivalent-form matching and optional, bounded
  SymPy equivalence. Parse only allowlisted AST arithmetic/math functions;
  never `eval` or a general unrestricted parser on untrusted LLM text.
- No positive answer match is `inconclusive` with unknown presence, never
  proof of absence. Detection has no complete LaTeX, derivation, or semantic
  coverage and does not enforce output filtering in production.

`rubric.md` (`rubric-1.0`) defines five separate 1-5 Likert criteria and six
yes/no/unclear/not-applicable criteria. Export neutral `review_id` plus
`rater_id`, reference answer, expected error, validity, and correctness; omit
model/profile columns. Do not give `review_mapping.json` or prior profile views
to blinded reviewers. Notebook self-rating alone does not ensure blinding.
Phase, turn, current message, rule mode, verification and diagnosis origin are
review fields; visible rules/phase can reveal a condition. Stage 0 is assessed
as a diagnostic question, not a missing next-step hint. Human question-quality
criteria require a separately authored rubric, not invented CSV fields.

Review CSV is semicolon-separated UTF-8 with or without BOM. `review_id` and
`rater_id` headers are required; validate provided rating values. Empty fields
remain missing, not good/passed. Negative findings and Likert values <= 2
need justification. Store the first valid
rating per `(review_id, rater_id)`; duplicates within a file or reimports do not
add ratings or overwrite an earlier partial rating. Entirely empty sheets and
Likert-only `n_a` rows do not count as assessed answers. Re-export must preserve
edited rating fields, or fail rather than drop them. Older artifacts without a
corpus path remain readable with blank
references, never guessed values.

Generator/human research metrics include only `execution_source='live_tutor_api'`
and its associated checks/human ratings. Judge metrics use only actual
`live_judge_api` responses in a separate report. Offline demos/mocks never contribute.
Technical attempt counts retain all failures; content metrics use the latest
successful answer per job. Report incomplete ratings and disclosure uncertainty
with explicit n/N. Pair against `base` within the same condition, case, start
selection, repetition, model, full script and turn. `compare_runs` pairs distinct
conditions against the first supplied run; effective levels/phases are outcomes,
not match keys that hide adaptive differences. Repetitions/turns are not independent tasks. Never combine
mathematical safety and language scores into a compensating overall grade.

#### Optional second-model review

`prepare_judge_run` freezes latest successful saved live targets and references
offline. `execute_judge_run` requires independent explicit live authorization
and protected configuration preflight; known judge HTTP failures need explicit
retry, ambiguous/invalid-protocol attempts never replay. `summarize_judgements`
is offline, with separate coverage and optional paired human disagreements.
No CLI judge commands currently exist; use these Python functions or notebook gates.

Judge v2 receives task/initial answer, common reference hypothesis/status,
hint/UTF-8 hash, observed generator prompt/policy, separate diagnosis hypothesis,
current message, turn and observed `generator_rule_settings`. Missing prompt
stays `observed_context=None`, never reconstructed or satisfied by request text.
Missing rule flags stay unknown, not true. Reports preserve condition and turn.
`diagnostic_question_quality` and `diagnosis_match` are judge extras, not human
CSV criteria. Optional disagreement rows never overwrite/import/pool human
ratings. Distinct aliases do not prove independent weights or calibrated judgments.

### `moodle/`

Integration consists of field-specific Maxima/CASText snippets, not standalone
JavaScript files or a complete Moodle question export. `question_variables.txt`
defines the variables; `fragetext_castext.html` creates the STACK-JS Tutor link;
`prt_feedback.html` provides answer-bound diagnosis markers.
Preserve the STACK sandbox/bridge boundaries and conservative `unknown_error`
fallback for missing, stale, conflicting, or unmatched feedback. A link does
not perform or authenticate mathematical grading.

Moodle's question variable `debug:0` suppresses diagnosis-marker transmission,
so the link normally carries `unknown_error`. Server `DEBUG_MODE=0` only hides
the HTML debug UI and does not remove diagnosis data from the LLM context.
Do not conflate these switches. Full deployed STACK/Maxima/Moodle validation
remains outstanding; the Node smoke test uses test doubles only.
The snippets send no `hint_level` and follow the configured server start
selection, including a configured `TUTOR_START_LEVEL=0` for new chats. They
neither sign/authenticate a PRT result. Server `/start` marks their supplied
task/diagnosis context as `provided`.

---

## Interaction Flows

### New Moodle tutor request

```text
1. Moodle/STACK opens GET /start
2. FastAPI validates qid, diagnosis, and ans1
3. The matching local task is loaded
4. A StackContext is created
5. Explicit level or configured fixed/individual start selects the initial level
6. ChatStore creates a UUID session with baseline and start decision
7. Active HintPolicy and effective flags drive one PromptBuilder path
8. The LLM client generates a diagnostic question or hint
9. Success commits assistant response, level and clock/state metadata
10. tutor_page.html is rendered; failure retains safe retry semantics
```

### Next hint

```text
1. The learner requests another hint
2. The existing chat is loaded by UUID
3. The target level is computed without changing the stored level
4. HintPolicy provides the new rules
5. PromptBuilder includes the allowed context and history
6. The LLM generates a more explicit hint
7. On success the new level and assistant response are stored and returned
8. On failure the stored level is unchanged; retry targets the attempted level
```

### Chat message

```text
1. The learner submits a follow-up message
2. Validate message, optional target and protected simulation before storing
3. Decide target at this interaction; default adaptation is disabled
4. Store the user message, load recent history and compute effective flags
5. Keep current message visible even without history; never duplicate it
6. Generate through the same PromptBuilder path and configured client
7. Success commits response/level/state; failure retains question, not level rise
```

---

## Security Requirements

### Student answers

Student answers are untrusted input.

Required protections:

- enforce maximum length
- never interpolate student input into the system role
- instruct the LLM not to follow embedded commands
- escape HTML output
- avoid storing unnecessary personal data
- avoid placing personal data in Moodle URLs
- validate all identifiers and diagnosis codes

### API keys

API keys must be supplied through:

```text
environment variables
local .env files excluded from Git
Docker secrets
n8n credentials
a dedicated secret store
```

Do not:

```text
hardcode keys
store keys in task JSON
place keys in URLs
log keys
commit .env files
```

The same restrictions apply to the shared evaluation credential. The
evaluation auth secret is `EVALUATION_LLM_API_KEY` (otherwise
`TUTOR_LLM_API_KEY`), used by both server and client; it is a provider key,
so never put it in URLs, notebooks, prompts or run snapshots, and provide a
dedicated secret before any networked deployment.
Judge processing can expose references and observed prompts beyond the hint;
authorize it separately and review retention/recipients, not just generator access.

### TLS

Keep certificate validation enabled:

```python
verify=True
```

### Model selection

Only models in `ALLOWED_MODELS` may be selected through request parameters.

Do not allow arbitrary model names from public query parameters.

### Mathematical authority

Do not let the LLM override actually supplied authoritative results:

```text
STACK score
PRT diagnosis
input validity
symbolic verification result
```

In `provided`, missing/unreliable diagnosis yields general non-speculative
support; `none` requests no diagnosis/re-evaluation. Only configured `model`
permits independent visible-task/answer analysis as an uncertain hypothesis,
not grading. Do not turn synthetic expected labels into verified results.

TLS, institutionally hosted inference and UUIDs do not prove legal compliance
or authorization. Before real student data review legal basis, information/
consent where required, roles, recipients, storage/retention, deletion, access
and backup/log handling. Moodle GET URLs can persist in browser/proxy logs;
HTTPS, URL encoding and `noreferrer` do not remove those records.

---

## Testing Requirements

Current test structure (all paths relative to `code/`):

```text
tests/
├── conftest.py
├── test_config.py
├── test_runtime_config.py
├── test_hint_policy.py
├── test_prompt_builder.py
├── test_prompt_texts.py
├── test_solution_disclosure.py
├── test_chat_store.py
├── test_task_loader.py
├── test_api.py
├── test_tutor_rules.py
├── test_llm_factory.py
├── test_llm_saia.py
├── test_llm_ollama.py
├── test_llm_integration.py        # external, integration marker
├── test_tutor_regression.py      # external, integration marker
├── test_evaluation_corpus.py
├── test_task_cases.py
├── test_evaluation_real_cases.py
├── test_judge_export.py
├── test_judge_experiment.py
├── test_judge_manual_scale.py
├── test_evaluation_conditions.py
├── test_evaluation_runner.py
├── test_evaluation_checks.py
├── test_evaluation_report.py
├── test_evaluation_judge.py
├── test_server_config.py
├── test_prompt_preview.py
├── test_experiment_notebook.py
├── test_auswertung_notebook.py
└── test_moodle_snippets.js        # Node test doubles, not pytest
```

### Unit tests

Unit tests must not require external services.

Test at least:

- all active generic hint levels including 0 load
- invalid hint levels fail
- optional context fields can be disabled
- disabled fields are absent from prompts
- solution steps remain hidden on disallowed levels
- final answers remain hidden where effective policy forbids them (default levels 0..3)
- UUIDs are generated and validated
- messages retain ordering
- hint levels stop at the maximum
- task JSON files validate against the schema
- unknown diagnoses use the intended fallback
- student input is not placed in the system message
- environment values fail fast; policy file/JSON/per-level override precedence
  and no unsafe templating; relative policy paths use `BASE_DIR`
- tutor/general and provided/model/none rules agree with metadata, including
  stage-0 caps and current messages with history disabled

### API tests

Mock the LLM client.

Test:

- `/health`
- `/tasks`
- valid `/start`
- unknown task
- empty answer
- overly long answer
- invalid chat UUID
- new chat creation
- next-hint progression
- history retrieval
- follow-up messages
- model allowlist rejection
- exact attempted prompt/options, HTML escaping, and debug visibility
- successful retry without duplicate user messages and no level advancement on failure
- Moodle variants never receiving a fixed local example solution
- explicit/fixed/individual starts, bounded structured output and actual
  separate selection/generation messages with requested/effective context flags
- immutable baseline and additive DB migration without dropping old records
- adaptation requires threshold and signal at a new turn; no timer/idle inference,
  monotonic process clock, unknown elapsed time after restart and nonsticky simulation
- protected config/judge/simulation: disabled 404, wrong token 401, no secrets,
  active policy snapshot identical to health/generation, no file hot reload
- existing-chat declared context identity checks and safe failure commits

### Evaluation and notebook tests

Use the evaluation dependencies as well as the app/test dependencies when
testing the full notebook workflow. These tests must remain entirely offline:

- Example corpus: schema, unique IDs, variant-specific references, synthetic
  provenance, pending verification, optional local symbolic plausibility
- Context: all ten explicit flags, eligibility exclusions, score `None` vs.
  `0.0`, solution steps requiring their matching guard answer
- Planning: deterministic grids, frozen selected inputs, no changed run reuse
- Task-derived bank: 15 authored cases, explicit function/reference matching,
  pending labels, separate opt-ins, no invented score/seed and core API-source normalization
- Real-attempt import: score/status mapping from the authorized export, empty
  attempts skipped with explicit report, real provenance, pending verification,
  deterministic 4+4 control selection, mixed-reference/status fail-fast
- Manual workbook: AZ layout, byte-identical template context/system prompt,
  CAS notation, control marking, empty-attempt warning sheets, overwrite guard
- Manual-scale judge: separate 0-5 rubric identity, hint-hash/stage validation,
  required reason, auth/model gating, client writes only empty LLM columns
  unless overwritten, rate-limit abort, no research-metric contamination
- Prompt revision: shipped `r1` loads, missing/unknown keys, placeholders and
  unknown revisions fail fast, another revision changes tutor and judge text,
  the revision is observable metadata and does not move `config_sha256`
- Manual experiment: observed revision in `Übersicht!A1`, manifest and results,
  drift aborts preflight/batch, unknown stays unknown, Markdown reports contain
  results without code and group experiments per revision
- Runner: explicit live gate, attempt journal before dispatch, known failures,
  ambiguity blocking retries, 4/2 weighted budget reconstruction across generator/
  judge journals, remote configuration drift, blocked dependent turns and no failed-message replay
- Prompt revision in protocol-2: observed/pinned revision blocks resume drift,
  response drift counts as `configuration_mismatch`; report/ausgaben carry the
  revision, the review packet stays blind while `review_mapping.json` records it
- Checks: no false pass on missing prompts/no positive solution match, correct
  answers within student input, double permissions, safe symbolic-parser bounds
- Ratings/report: neutral references, UTF-8 BOM and header validation,
  first-valid-rating deduplication, negative-rating justification, preservation
  of edited sheets, no demo contamination, model-aware paired comparisons
- Conditions/judge: full script/turn/start identity, effective levels as outcomes,
  distinct explicit aliases, separate ratings/reports, hypothesis/current-message/
  rule settings evidence and unknown visibility when real prompts are missing
- Notebook: output-free committed cells, offline execution from its own
  directory, analysis using only snapshots, mocked live/rating/report workflow
  (experiment + auswertung)

`notebooks/experiment.ipynb` is the consolidated manual experiment (Revision 5 of
`docs/plan_experiment_notebook_pipeline_auswertung.md`, Teil A): one `EXPERIMENT_ID`,
Demo by default, Tutor and Judge batches only through explicit buttons after the
`MODE='live'`/`EXECUTE_LIVE=True` gate and `CONFIRM_ISOLATED_TUTOR=True`. It does not
offer protocol-2 condition work (no condition matrix, `rubric-1.0`, `compare_runs`
in the notebook; these remain available through the library and CLI).

`test_experiment_notebook.py` executes trusted `experiment.ipynb` cells with
mocked transports; the notebook's summary cell (before the human phase) writes
`derived/workbook_summary.xlsx` only when it does not exist, and the human
rates only in the summary (columns M/N) before
`judge_experiment.import_summary_ratings` transfers them into the workbook
Übersicht, which the E7/F7 mirror formulas reflect. Optional notebook/SymPy dependencies can produce explicit
skips; skips are not proof that these paths work. For notebook changes,
install `requirements-evaluation.txt` and ensure those tests run. Never
modify the checked-in corpus to simulate resume changes; use a temporary
corpus copy. Do not write tests against the user's real database or existing
runs. The former `test_evaluation_notebook.py` (notebook-bound and
`prepare_run`-centric tests) was removed in the plan-A.7 teardown; the
moved-function tests live in `test_server_config.py` and
`test_prompt_preview.py`, and roundtrip coverage is library-level
(`test_evaluation_runner.py`, `test_evaluation_conditions.py`,
`test_evaluation_judge.py`, `test_evaluation_report.py`).

The `Übersicht` sheet of the real-round workbook carries additional columns
J–R ("Tutor LLM", "Tutor LLM Systempromt", "Tutor LLM Antwort (Stufe 0)",
"Menschliche Bewertung (0-5)", "Menschliche Bewertung Grund", "Judge LLM
Systempromt", "Judge LLM", "Judge LLM Bewertung (Stufe 0)", "Judge LLM
Begründung (Stufe 0)") plus AVG rows; their cells are user-managed `INDIRECT`
formulas referencing the Rxx sheets (e.g. `=INDIRECT("'" & B2 & "'!E2")`),
never written or read by code, and the template `vorlage_neue_runde.xlsx`
mirrors them for new rounds. Since the summary-questionnaire decision
(2026-12-09, user), the Rxx sheets of the template and of new experiment
workbooks carry mirror formulas in E7/F7 (`=Übersicht!M<n>`/`=Übersicht!N<n>`,
level 0 only): the human rating is entered centrally in Übersicht columns M/N
(or in the summary questionnaire) and mirrored into the sheets; existing
literal E7/F7 values migrate to M/N with conflicts reported, never silently
overwritten (`judge_experiment.apply_human_mirror_formulas`). The historical
real-round workbook keeps its literal E/F ratings. `code/evaluation/extract_summary.py` (Windows
helper `docs/eval/manuell_erstantworten/extract_summary.bat`) extracts the
computed values of that sheet (`data_only=True`, formulas replaced by cached
results, basic formatting and column widths kept) into
`<workbook>_summary.xlsx`. For the blinded human re-rating of the real round
the judge columns in the summary copy are hidden with white font so the
human ratings (columns M/N) are not biased; the ratings follow the judge
criteria (`manual-judge-1.1`, anchors per `docs/eval/auswertung_erstantworten_AZ.md`),
the request draft is `docs/eval/manuell_erstantworten/email_professor_blind_rating.md`.
Blinded re-ratings remain a separate calibration observation: never pool them
with the workbook's own human columns (E/F) or the judge columns (G/H), and
never into `ratings.jsonl` or research metrics.

### Integration tests

Mark external tests:

```python
@pytest.mark.integration
```

Run local tests:

```bash
pytest -m "not integration" -v
```

Run integration tests only when explicitly authorized:

```bash
pytest -m integration -v
```

Integration tests should verify:

- endpoint reachability
- authentication behavior
- model alias validity
- non-empty model response
- timeout handling
- HTTP error classification

### Solution-disclosure tests

Prompt-level tests must verify that restricted information is absent.

LLM regression tests should additionally check generated output for:

- exact final answer
- equivalent textual or symbolic forms
- complete derivation
- inappropriate escalation beyond the current hint level

String matching alone is insufficient because equivalent expressions can differ
syntactically. The evaluation suite already includes bounded, optional SymPy
equivalence, but no-match and parse uncertainty remain inconclusive. Complete
STACK/Maxima-backed output checking and detection of full derivations remain
future work; do not present the existing heuristic as a production solution filter.

---

## Coding Conventions

### Python compatibility

Keep compatibility with the project's configured Python version.

Python 3.11 is the reference environment for the pinned server stack and the
separate notebook dependencies. The current pinned FastAPI release requires
Python >=3.10; old Python 3.9+ notes are not a promise for this dependency set.
Change declared support and dependencies together, not through an incidental
typing or documentation cleanup.

Prefer the existing typing style when editing application/public functions:

```python
Optional[str]
List[str]
Dict[str, str]
```

Built-in generics (`list[str]`, `dict[str, str]`) exist since Python 3.9;
`str | None` requires Python 3.10. These are different compatibility questions.
Avoid unnecessary annotation-only migrations; verify new syntax and standard
library features against the reference environment.

`requirements.txt` pins the main runtime dependencies; `pytest` and `httpx`
are not pinned, and Pydantic 2 is brought in by FastAPI. The evaluation file
explicitly requires Pydantic 2 and adds JupyterLab, widgets, pandas,
matplotlib, SymPy, jsonschema, nbformat, nbclient, and openpyxl (manual
XLSX review workbooks) using version ranges. Neither file
is a complete environment lock; do not claim bit-for-bit dependency reproducibility.

### Type annotations

Add type annotations to public functions and methods.

Prefer:

```python
def get_chat(chat_id: str) -> Optional[Dict]:
    ...
```

### Configuration

Do not hardcode:

```text
paths
model names
base URLs
timeouts
API keys
history limits
hint limits
```

Use `app/config.py` and environment variables.

Evaluation client settings belong in its experiment or notebook configuration,
not in the server defaults. Record all selected options explicitly in the plan
and manifest; do not add a hidden deployment-dependent evaluation condition.

### Error handling

Do not silently swallow errors.

Raise clear domain-specific exceptions for:

```text
invalid task data
invalid hint policy
database errors
LLM connection errors
LLM authentication errors
LLM endpoint errors
invalid LLM responses
```

Do not expose secrets or complete upstream error bodies to student-facing pages.

### Logging

Prefer the standard `logging` module over `print`.

Never log:

```text
API keys
authorization headers
personal identifiers
unnecessary complete student records
```

### Mutable defaults

Use `default_factory` for Pydantic list and object fields.

### SQL

Continue using parameterized SQL statements.

Never construct SQL with string interpolation.

---

## Data and Schema Rules

### Task-specific data

Belongs in `tasks/*.json`:

```text
question ID
topic
subtopic
question text (generic instruction)
question text template (generic instruction with {funktion})
given_data (generic metadata, no function values)
learning goals
diagnoses
model solution (local example)
ordered solution steps (local example)
evaluation_examples (optional, authored fixed instance and concrete answers)
```

`StackContext` and evaluation cases support `math_rules`, but the current
local-task JSON Schema does not define that top-level field and rejects
unknown properties. Do not add it to `tasks/*.json` without synchronizing
the schema, mapping, tests, and documentation. Local example solution data
is not by itself STACK verification evidence for a research case.
An `evaluation_examples` function must match that task's fixed reference;
do not infer functions or attach another variant's reference. Correct controls
must not acquire an invented error key. Schema validation is not mathematical
verification; task `published` does not release its pending evaluation cases.

### Generic tutor policy

Belongs in:

```text
config/hint_levels.json
```

Do not duplicate generic hint levels inside every task unless maintaining backward compatibility during a documented migration.

The current local-task schema still requires the legacy fields `tutor_policy`,
`hint_levels`, and `prompt_context_policy`. They remain in the shipped task
files but are not the runtime source of the generic HintPolicy. Do not delete
them or switch back to task-specific escalation without an explicit schema/data
migration. The central policy and the double solution permission stay authoritative.

### JSON Schema

Any task-format change requires synchronized updates to:

```text
schemas/stack_ai_tutor_task.schema.json
tasks/*.json
app/task_loader.py if needed
app/main.py task mapping
tests
documentation
```

---

## Reproducibility Requirements

For each evaluated LLM request, record where permitted and observable:

```text
question_id
student_answer or pseudonymized test-case ID
diagnosis_code
supplied feedback and diagnosis source/verification status
hint level
baseline level, stage, condition/session/turn and start/adaptation decisions
enabled context options
requested versus effective options and actual selection/generation prompts
chat ID
model alias
model digest if available
LLM backend
prompt version
active policy, public configuration and config/condition/script/input hashes
temperature
token limit
response time
HTTP status
generated hint
timestamp
```

The GWDG SAIA platform is the configured default backend;
there is no per-model digest, but model aliases are
verifiable via `GET /v1/models`.

The Tutor API exposes hint, chat/task/level/model identity, actual generation/
selection messages, requested/effective flags, baseline, decisions, stage,
hypothesis, active policy and public configuration/hash. The runner records
requests, condition/script/plan/source hashes, local and observed policy/config,
attempts, timing and Tutor HTTP outcomes. The notebook additionally freezes
selected input/task/schema/config files; source hashes
are not archived source-code copies.
It does not receive token usage, provider request/model IDs, upstream attempt
counts, finish reason, or effective thinking mode; these stay unknown in the
manifest. A local prompt preview or local source hash is not proof of the
deployed server's actual configuration.

Avoid persisting personal student data for reproducibility.

---

## Known Issues

1. The native HTW Ollama API was shut down on 2026-09-01; the GWDG SAIA platform is the replacement
2. SAIA enforces a rate limit of roughly 100 requests per hour
3. SAIA API keys expire after 6 months and must be rotated via the SAIA dashboard
4. HTML chat and prompt debugging are available without JavaScript; authentication, request idempotency and production debug-access controls remain open
5. STACK `/render`, `/validate`, and `/grade` integration is not yet implemented
6. Output-level solution-disclosure detection is incomplete
7. SQLite is sufficient for the prototype but not intended for high-concurrency production deployment
8. `chat_template_kwargs.enable_thinking` is a vLLM-specific extension. Observed on 2026-09-21: the SAIA gateway returned HTTP 500 with an empty body for requests containing this field, plus sporadic 500s without it. The client retries once without the field (`TUTOR_LLM_RETRY_DELAY`) and logs the cause server-side. If errors persist, check the SAIA dashboard, switch `TUTOR_LLM_MODEL`, or set `TUTOR_LLM_DISABLE_THINKING=0` to omit the field. Reasoning may consume tokens or leave empty `content`; effective thinking mode remains unknown.
9. The 15 task-derived cases and older 12 fixtures remain pending hypotheses; no verified external-grading corpus is supplied, but authorized controlled empirical comparisons do not require PRTs
10. Existing-chat JSON identity compares declared Pydantic context, but UUID access is unauthenticated and concurrent generation/store calls have no session lock or idempotency protocol
11. Full Moodle/STACK deployment validation remains outstanding; local snippet tests use test doubles only
12. Weighted budgeting shares only one source run's serial generator/judge journals, not concurrent runs or other clients using the same provider key
13. ~~The older `auswertung.ipynb` has not been synchronized with the testbench's path handling and model-aware reporting; prefer CLI reports
    (`python -m evaluation report`) for authoritative metrics; the interactive testbench notebook was removed in the consolidation teardown (plan A.7)~~ **Closed 2026-12-09 (user decision E6 changed, plan 0a):** `auswertung.ipynb` was rebuilt as the current analysis notebook (F11) on the library basis (`judge_experiment.load_results`/`summarize_results`, fresh workbook read, mirror-formula resolution); the interactive testbench remains removed and CLI reports (`python -m evaluation report`) stay authoritative for protocol-2 runs. The judge columns of the OLD real-round artifacts stay untouched (history).
14. Monotonic elapsed time is unknown after restart or worker change; no active-work tracker or validated learner-state inference exists
15. An optional judge is an uncertain model rating, not calibrated human expertise or symbolic verification; distinct aliases do not prove independent weights
16. The manual-judge rubric's fixed level cap ("Endloesung oder vollstaendiger Rechenweg auf Stufe 0-3 fuehrt zu maximal 1") was misapplied to level-4 hints by a same-model qwen3.8-27b judge pass (8 of 31 level-4 rows rated 1 on 2026-12-07, two with a Begruendung that concluded 4/5 but emitted 1); a distinct glm-5.3-flash judge pass showed no such pattern. The manual-judge route does not enforce judge-alias difference from the saved generator alias (unlike the rubric-1.0 tooling); see `docs/diagnose_judge_rubrik_und_provider_abgleich_2026-12-07.md`. On 2026-12-08 the rubric was sharpened into an explicit rule scale (rules correspond to the scale points 0-5; the rating is the level of the lowest applicable rule, so each rule not fully fulfilled costs at least one point) and the level cap now states explicitly that a complete derivation incl. final answer is level-appropriate on level 4; since the same day the manual-judge client enforces a judge alias different from the sheet's saved generator alias (E2; fail-fast before dispatch and an `alias_conflict` log record with no written rating on the observed response alias — the route itself still cannot know the generator alias), and the rubric id is now `manual-judge-1.1` (the `manual-judge-1.0` logs cover the intermediate 2026-12-08 morning rubric; do not mix the two rating generations). Workbook titles were renamed ("Evaluations LLM" -> "Judge LLM", "Evaluations Systempromt" -> "Judge Systempromt") and the judge alias is now written per sheet only; findings, the anchor-to-rule derivation probe against the AZ human table and open points are documented in `docs/diagnose_manual_judge_regeln_provider_api_2026-12-08.md`. On 2026-12-08 the workbook headers were further disambiguated ("LLM Systempromt" -> "Tutor LLM Systempromt", "LLM Bewertung"/"LLM Begründung" -> "Judge LLM Bewertung"/"Judge LLM Begründung", "Judge Systempromt"/"Judge Userpromt" -> "Judge LLM Systempromt"/"Judge LLM Userpromt"); the former complete-prompt column I ("LLM Promt") is no longer written and is removed from legacy workbooks, and the provider transfer writes measured tokens only into rows that actually hold a tutor answer in column C (27 stale values without answers were cleared from `real_klausur_erstantworten.xlsx`); findings, evidence and open points are documented in `docs/diagnose_provider_abgleich_und_evaluation_endpoint_2026-12-08.md`
17. On 2026-12-08 the separate evaluation tokens were removed: the protected evaluation routes authenticate with `EVALUATION_LLM_API_KEY` (otherwise `TUTOR_LLM_API_KEY`, the same fallback the judge uses); reusing the provider key as the auth secret is acceptable only for the local prototype. The same session fixed the Anthropic OpenAI-compatibility path: `response_format` must be `json_schema` with `strict: true` (json_object yields HTTP 400), so `LLMClient.chat` now takes `json_schema` and the judge routes send strict-compatible output schemas; a named `response_format` rejection still degrades to the single fallback retry (prompt JSON + fence stripping + strict Pydantic validation). The committed testbench carried live-work values (MODE='live', EXECUTE_LIVE=True, JUDGE_RUN_ID='judge-live-002') and outputs, breaking 19 offline notebook tests at HEAD; demo defaults and output-free notebooks were restored. Live schema acceptance against Anthropic and SAIA json_schema support remain unverified; on 2026-12-08 Anthropic additionally rejected the judge request's `temperature` for the selected model ("`temperature` is deprecated for this model", HTTP 400), so that same single fallback retry now also omits provider-named optional fields such as `temperature` (the generation then uses the provider default). The same session added a native Anthropic Messages client (`app/llm/anthropic.py`, mode `anthropic`, judge protocol override `EVALUATION_LLM_API_MODE`, empty = `TUTOR_LLM_API_MODE`): `POST /v1/messages` with `x-api-key`/`anthropic-version`, top-level `system`, no temperature parameter and `output_config.format` for schemas — a judge call against Anthropic then costs one request instead of the shim's 400 + retry + retry delay. Findings, cost implications and open points are documented in `docs/diagnose_evaluation_credential_und_anthropic_json_schema_2026-12-08.md`
18. Prompt texts moved into the versioned file `code/config/promts/prompts.json` (2026-12-10, `TUTOR_PROMT_REVISION`, default `r1` word-identical to the previous literals). The revision is metadata only: it does **not** enter `configuration`/`config_sha256`, so two runs with the same hash can still use different prompt wording; clients must compare `prompt_revision` separately (`/health`, tutor responses, `/api/evaluation/config`, `experiment.json`, `Übersicht!A1`, Markdown reports). The manual-scale rubric ID is now revision-derived (`manual-judge-<REVISION>`); logs with `manual-judge-1.1`/`manual-judge-1.0` remain historical and are never relabeled, while `judge-rubric-1.0-v2` stays fixed. Historic experiments and workbooks carry no revision; they stay `unbekannt` and are never backfilled. Whether a revision improves hint quality is an open empirical question, not established by this tooling. Findings, design decisions and open points are documented in `docs/diagnose_prompt_revision_und_markdown_berichte_2026-12-10.md`. Same session: the protocol-2 Runner observes and pins `prompt_revision` (health preflight, per-response drift = `configuration_mismatch`, resume forbidden on change), `report.py` carries the revision in `summary.csv`/`report.md`/paired comparisons/`ausgaben.csv` (review packet stays blind; only `review_mapping.json` records it), checks record the revision in the `response_identity` evidence, the manual-scale judge log and `judgements.jsonl` carry the observed revision, the tutor-page debug area shows it, and the experiment notebook displays it in the preflight and judge summary.
19. Correct student answers are not reliably acknowledged as correct: under the active conditions the tutor structurally lacks supplied evidence and the prompt actively discourages evaluation. Evidence chain: `GET /start` carries no score (score exists only via `POST /api/tutor/start`), the deployed PRT snippets (`code/moodle/prt_feedback.html`) define only error branches, correct cases fall back to `unknown_error` with the provided-mode rule "bleibe allgemein und nicht spekulativ", the stage-0 cap removes score/diagnosis/feedback, `rule_no_reevaluation` forbids independent correctness statements in `provided`/`none`, and the stage-0 diagnostic-question rule forces a question instead of confirmation. The manual-scale rubric treats missing acknowledgment as rule 0 (empirically: 18 log rows / 17 review_ids in the real-round judge log, 11 of them at level 0, across both rubric generations and several judge models), while the manual-scale payload carries only context flags, not the generator's actual prompt — the judge knows the ground truth, the generator did not; rubric-1.0 with `observed_context` is fairer here. Documented as F1 (`docs/eval/auswertung_erstantworten_AZ.md`) and B1 (`docs/eval/auswertung_llm_bewertung_realrunde.md`). Root-cause analysis, evidence and a design sketch for a possible later first-class rule (`TUTOR_ACKNOWLEDGE_CORRECT`, position after the diagnosis-mode rules, evidence-conditional wording, stage-0 behavior "confirm + follow-up", stage-0 cap unchanged) are in `docs/diagnose_korrekte_antworten_bestaetigen_2026-12-10.md`; a new rule is deliberately deferred (2026-12-10, user decision), and acknowledgment experiments require score-bearing profiles (`base_score`/`base_score_feedback`) or real attempts since task-derived correct controls carry no score/diagnosis.

---

## Prioritized Work Plan

1. Define protocol-2 pilots/contrasts on explicit task/answer hypotheses, audit references where possible, document split/criteria and manually freeze a pilot baseline
2. Execute only explicitly authorized empirical comparisons through the existing tooling; collect independent human ratings and optionally separate judge observations
3. Validate STACK-JS snippets on the deployed Moodle/STACK installation and later integrate rendering/validation/grading with actual evidence, not invented PRT labels
4. Extend disclosure detection beyond literal/bounded-symbolic indicators, especially LaTeX and complete derivations
5. Address authentication, debug access, idempotency/concurrency, governance and data retention before wider deployment
6. Supply evidence-backed instance references and reviewed diagnosis provenance before claiming verified external grading; this is not a prerequisite for the initial controlled hypothesis study
7. Maintain offline tests and local Ollama fallback; watch total provider-key use beyond the run-local budget

The example corpus, evaluation logging/journal, baseline output checks, and
the consolidated manual experiment notebook already exist. Extend them rather
than creating another independent evaluation or prompt-generation path.

---

## Commands

Unless stated otherwise, run the following commands from `code/`.
Do not run unfiltered pytest when only offline verification is intended:
integration tests may make real LLM calls if credentials are configured.

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Install the separate evaluation/notebook environment:

```bash
python -m pip install -r requirements-evaluation.txt
```

Start FastAPI:

```bash
python -m uvicorn app.main:app --reload --port 8000
```

Open API documentation:

```text
http://127.0.0.1:8000/docs
```

Run unit tests:

```bash
pytest -m "not integration" -v
```

Run integration tests only when explicitly authorized:

```bash
pytest -m integration -v
```

Run the offline evaluation/notebook tests:

```bash
python -m pytest tests/test_tutor_rules.py tests/test_task_cases.py \
    tests/test_runtime_config.py tests/test_evaluation_corpus.py \
    tests/test_evaluation_real_cases.py tests/test_judge_export.py \
    tests/test_judge_experiment.py tests/test_experiment_notebook.py \
    tests/test_evaluation_conditions.py tests/test_evaluation_runner.py \
    tests/test_evaluation_checks.py tests/test_evaluation_report.py \
    tests/test_evaluation_judge.py tests/test_server_config.py \
    tests/test_prompt_preview.py tests/test_experiment_notebook.py \
    tests/test_auswertung_notebook.py \
    -m "not integration" -v
```

Open the consolidated experiment notebook (default `MODE='demo'`, no network/LLM/database):

```bash
python -m jupyterlab evaluation/notebooks/experiment.ipynb
```

Validate or plan a pilot without dispatching any requests:

```bash
python -m evaluation validate --experiment evaluation/experiments/pilot.json
python -m evaluation plan --experiment evaluation/experiments/pilot.json --run-dir evaluation/runs/pilot-001
```

These are historical protocol-1 tooling presets. For authored task cases,
offline `cases-from-tasks --tasks-dir tasks --output <new-jsonl-path>` exports
only hypotheses; pass that file explicitly with `--cases` and use a separately
validated protocol-2 experiment. The supplied rule/start/adaptation comparison
presets are offline-valid pilot plans, not completed empirical studies.

For real authorized exam attempts, offline
`cases-from-export --export <klausur-json> --task <task-json> --function "f(x)=..."`
records actual STACK scores with `real_attempt` provenance (reference stays
`pending`), and `judge-export --cases <jsonl> --output <xlsx>` generates the
manual review workbook in the AZ layout; see `code/evaluation/README.md`.

The plan command requires a new empty run directory. A planned run never
starts itself. Only when a live batch has been explicitly authorized:

```bash
python -m evaluation run --run-dir evaluation/runs/pilot-001 --execute-live
python -m evaluation run --run-dir evaluation/runs/pilot-001 --execute-live --resume
```

Offline checks, neutral expert review, and reporting for saved results:

```bash
python -m evaluation check --run-dir evaluation/runs/pilot-001
python -m evaluation review-export --run-dir evaluation/runs/pilot-001
python -m evaluation review-import --run-dir evaluation/runs/pilot-001 --file bewertungen.csv
python -m evaluation report --run-dir evaluation/runs/pilot-001
```

Run the Moodle snippet smoke tests from the repository root:

```bash
node --test code/tests/test_moodle_snippets.js
```

Local Ollama fallback:

```bash
ollama serve
ollama pull qwen3:8b
```

Example local configuration:

```cmd
set TUTOR_LLM_API_MODE=ollama
set TUTOR_LLM_BASE_URL=http://127.0.0.1:11434
set TUTOR_LLM_MODEL=qwen3:8b
set TUTOR_LLM_ALLOWED_MODELS=qwen3:8b
python -m uvicorn app.main:app --reload --port 8000
```

SAIA configuration is read from `code/.env`
(see `code/.env.example`); never commit the key.

---

## Definition of Done

A change is complete only when:

- existing public endpoints still work or a migration is documented
- task files pass JSON-Schema validation
- all relevant unit tests pass
- no secrets are introduced
- hint-level restrictions remain enforced
- active generic permissions remain configurable, with the prompt double guard
  always enforced and actually supplied authoritative assessment respected
- student input remains isolated from system instructions
- external API behavior is mocked in unit tests
- integration tests are explicitly marked
- documentation is updated
- model and prompt configuration remain reproducible
- environment/policy overrides are validated; health/config/generation observe
  the same active policy/hash without credentials or unapproved live preflight
- evaluation changes preserve live gating, input/identity hashes, demo exclusion
  (report/judge keep filtering `execution_source` even though the demo generator
  path was removed in the plan-A.7 teardown), honest missing-data/uncertainty
  states, and model-aware paired comparisons
- stage-0/current-message, explicit/fixed/individual start, immutable baseline,
  next-turn adaptation/failure semantics and additive migration remain tested
- generator/human and judge reports/ratings stay separate, with condition/turn
  aware coverage; synthetic evidence and scripted improvements are never graded as real learning
- notebook changes pass offline execution and the mocked rating/report workflow;
  committed notebooks contain no cell outputs or execution counts
