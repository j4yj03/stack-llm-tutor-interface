"""Explicit, credential-free server configuration reads.

Moved here in the plan-A.7.3 teardown from `evaluation/notebook.py`.
`fetch_server_configuration` is an explicit read gate, independent of
generation; it never fetches in demo/analyze mode. `load_expected_configuration`
reads a validated, credential-free public configuration snapshot offline.
"""

import json
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

from evaluation import runner
from evaluation.corpus import validate_public_configuration
from evaluation.credentials import evaluation_credentials
from evaluation.runner import RunnerError


def _configuration_snapshot(value: dict) -> dict:
    public = validate_public_configuration(value)
    if {"rule_id", "judge_model", "judge_parameters"} <= set(value):
        from evaluation.judge import _checked_configuration

        public = _checked_configuration({
            **public, **{key: value[key] for key in ("rule_id", "judge_model", "judge_parameters")},
        })
    for credential in evaluation_credentials():
        if credential in json.dumps(public, ensure_ascii=False):
            raise RunnerError("Evaluation credentials cannot enter a public configuration snapshot")
    return public


def load_expected_configuration(path: Path) -> dict:
    """Read a validated, credential-free public configuration offline."""
    return _configuration_snapshot(json.loads(Path(path).read_text(encoding="utf-8")))


def fetch_server_configuration(
    base_url: str,
    *,
    mode: str,
    fetch: bool = False,
    http_timeout: float = 420.0,
    transport: Optional[Callable] = None,
) -> Optional[dict]:
    """Explicit read gate, independent of generation; never fetch in demo/analyze.

    The Runner transport supplies X-Evaluation-Token from the local environment.
    No credential, transport error text or arbitrary response field is returned.
    """
    if not fetch or mode != "live":
        return None
    parsed = urlsplit(base_url)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise RunnerError("Tutor URL must not contain credentials, query or fragment")
    try:
        status, body, error, _detail = (transport or runner._request_transport)(
            "GET", base_url.rstrip("/") + "/api/evaluation/config", None, http_timeout,
        )
    except Exception:
        raise RunnerError("Protected configuration read failed; no transport details retained") from None
    if status != 200 or error is not None:
        raise RunnerError("Protected configuration read failed (HTTP " + str(status) + ")")
    try:
        return _configuration_snapshot(body)
    except (ValueError, TypeError, RunnerError):
        raise RunnerError("Invalid public configuration response") from None
