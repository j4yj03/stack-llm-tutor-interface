"""Offline-Pruefung von prompttools ohne Tk-Display oder Providerzugriff."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

from app import config

TOOL_PATH = Path(__file__).resolve().parents[1] / "tools" / "prompttools.py"
spec = importlib.util.spec_from_file_location("prompttools", TOOL_PATH)
assert spec is not None and spec.loader is not None
prompttools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prompttools)
AdminError = prompttools.AdminError
add_revision = prompttools.add_revision
blank_revision = prompttools.blank_revision
import_entry = prompttools.import_entry
main = prompttools.main
read_prompts = prompttools.read_prompts


@pytest.fixture
def prompts(tmp_path):
    target = tmp_path / "prompts.json"
    target.write_bytes(config.PROMPTS_PATH.read_bytes())
    return target


def test_copy_adds_revision_without_changing_old_content(prompts):
    original = prompts.read_bytes()
    entry = copy.deepcopy(read_prompts(prompts)["r1"])
    entry["description"] = "Neue Versuchsbedingung"
    add_revision(prompts, "r2", entry)
    saved = read_prompts(prompts)
    assert saved["r1"] == json.loads(original)["r1"]
    assert saved["r2"] == entry
    with pytest.raises(AdminError, match="existiert bereits"):
        add_revision(prompts, "r2", entry)
    assert saved == read_prompts(prompts)


def test_invalid_or_concurrent_edit_leaves_file_untouched(prompts):
    entry = copy.deepcopy(read_prompts(prompts)["r1"])
    before = prompts.read_bytes()
    with pytest.raises(AdminError, match="nichtleerer Text"):
        add_revision(prompts, "r2", blank_revision())
    with pytest.raises(AdminError, match="Revision:"):
        add_revision(prompts, "invalid name", entry)
    entry["tutor"]["role_tutor"] += " {secret}"
    with pytest.raises(AdminError, match="unbekannte Platzhalter"):
        add_revision(prompts, "r2", entry)
    assert prompts.read_bytes() == before
    entry = copy.deepcopy(read_prompts(prompts)["r1"])
    with pytest.raises(AdminError, match="extern geaendert"):
        add_revision(prompts, "r2", entry, expected_digest="wrong")
    assert prompts.read_bytes() == before


def test_cli_import_single_revision_and_rejects_bad_inputs(prompts, tmp_path):
    entry = read_prompts(prompts)["r1"]
    source = tmp_path / "import.json"
    source.write_text(json.dumps({"r2": entry}), encoding="utf-8")
    assert main(["--prompts", str(prompts), "import", "--revision", "r2", "--input", str(source)]) == 0
    assert read_prompts(prompts)["r2"] == entry
    assert main(["--prompts", str(prompts), "import", "--revision", "r2", "--input", str(source)]) == 1
    direct = tmp_path / "direct.json"
    direct.write_text(json.dumps(entry), encoding="utf-8")
    assert import_entry(direct, "r3") == entry
    direct.write_text('{"description":"one","description":"two"}', encoding="utf-8")
    with pytest.raises(AdminError, match="Doppelter JSON-Schluessel"):
        import_entry(direct, "r3")
