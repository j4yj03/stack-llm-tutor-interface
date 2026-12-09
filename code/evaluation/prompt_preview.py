"""Local pre-request preview and JSONL reading helpers.

Moved here in the plan-A.7.3 teardown from `evaluation/notebook.py`. The
preview imports only pure prompt/schema modules, never `app.main` or the LLM
client, and is not a reconstruction of a returned server prompt.
"""

import json
from pathlib import Path
from typing import Dict, List

from evaluation.runner import POLICY_PATH


def read_jsonl(path: Path) -> List[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def preview_messages(payload: dict) -> List[Dict[str, str]]:
    """Local pre-request preview, not a reconstruction of a returned prompt.

    Imports only pure prompt/schema modules, never app.main or the LLM client.
    Only an initial, directly selected level with explicit flags can be previewed.
    Individual selection, server defaults and follow-up history are not predicted.
    Local environment rules may still differ from the remote deployment.
    """
    if (not payload.get("stack") or payload.get("hint_level") is None
            or not isinstance(payload.get("context_options"), dict)):
        return []
    from app.hint_policy import HintPolicy, HintPolicyError
    from app.prompt_builder import PromptBuilder
    from app.schemas import ContextOptions, StackContext

    stack = dict(payload["stack"])
    if stack.get("diagnosis_source") == "synthetic_fixture":
        stack["diagnosis_source"] = "synthetic"
    local_policy = HintPolicy(path=POLICY_PATH)
    try:
        local_policy.get(payload["hint_level"])
    except HintPolicyError:
        return []
    return PromptBuilder(local_policy).build_messages(
        stack=StackContext(**stack),
        hint_level=payload["hint_level"],
        options=ContextOptions(**payload["context_options"]),
        history=[],
    )
