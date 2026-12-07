"""Reale Studierendenversuche aus einer authorisierten Klausur-Exportdatei.

Reale Versuche sind tatsaechliche STACK/PRT-Ergebnisse aus einem Deployment,
keine synthetischen Fixtures: `response_origin` ist `real_attempt` und die
lokale Referenz bleibt `pending`, bis ein unabhaengiger Audit existiert.
Der Importer ist offline und ruft die Tutor-API niemals auf.

Wichtig (AGENTS.md): Reale Versuchsdaten sind empirische Beobachtungen.
Diagnose-Hypothesen aus der Hypothesen-Datei bleiben Hypothesen und werden
nie als bereitgestellte Diagnose (`diagnosis_code`) in Tutor-Payloads
gesendet; sie leben nur in `evaluation_only.reference.expected_diagnosis`.
"""

import json
import re
import xml.etree.ElementTree as ET
from html import unescape
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pydantic import ValidationError

from evaluation.checks import symbolic_equivalence
from evaluation.corpus import CorpusError
from evaluation.models import Case, SCHEMA_VERSION, _require_id
from evaluation.task_cases import load_validated_task

STATUS_CORRECTNESS = {"Richtig": "correct", "Falsch": "incorrect"}
STATUS_EMPTY = "Nicht beantwortet"
_FUNCTION_PATTERN = re.compile(r"^f\(x\)=\S")
_PRT_TEXT_TAGS = ("prtcorrect", "prtpartiallycorrect", "prtincorrect")


def _ref(path: Optional[Path]) -> Optional[str]:
    if path is None:
        return None
    return str(path).replace("\\", "/")


def load_hypotheses(
    hypotheses_path: Path, task: Optional[dict] = None
) -> Dict[str, dict]:
    """Lade autorendefinierte Fehlerhypothesen (Anzeige/Referenz, nie Payload).

    Ohne Task (Generator-Rolle) bleibt die Diagnose-Key-Prüfung aus; mit
    Task werden unbekannte Diagnose-Keys strikt abgelehnt.
    """
    try:
        data = json.loads(hypotheses_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise CorpusError(
            "Invalid hypotheses file " + str(hypotheses_path) + ": " + str(error)
        ) from error
    if not isinstance(data, dict) or data.get("status") != "hypothesis":
        raise CorpusError(
            "Hypotheses file must declare status \"hypothesis\": "
            + str(hypotheses_path)
        )
    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        raise CorpusError(
            "Hypotheses file has no entries: " + str(hypotheses_path)
        )
    hypotheses: Dict[str, dict] = {}
    for entry in entries:
        if (not isinstance(entry, dict)
                or not isinstance(entry.get("answer"), str)
                or not entry["answer"].strip()):
            raise CorpusError(
                "Invalid hypotheses entry (answer required) in "
                + str(hypotheses_path)
            )
        key = entry["answer"].strip()
        if key in hypotheses:
            raise CorpusError(
                "Duplicate hypothesis answer in " + str(hypotheses_path)
                + ": " + repr(key)
            )
        entry["answer"] = key
        error_key = entry.get("expected_diagnosis")
        if error_key is not None and task is not None and error_key not in task["diagnoses"]:
            raise CorpusError(
                "Unknown expected_diagnosis " + repr(error_key)
                + " in hypotheses for answer " + repr(key)
            )
        hypotheses[key] = entry
    return hypotheses


def prt_feedback_from_question_export(
    question_export_path: Path,
) -> Dict[str, str]:
    """Liest die konfigurierten PRT-Feedbacktexte aus dem Fragenexport.

    Diese Texte sind Deployment-Anzeige-Texte, keine Bewertung durch dieses
    Werkzeug. Ein Fehlen bleibt explizit (leere Menge, Warnung im Report).
    """
    try:
        root = ET.parse(str(question_export_path)).getroot()
    except (ET.ParseError, OSError, UnicodeError) as error:
        raise CorpusError(
            "Invalid question export "
            + str(question_export_path) + ": " + str(error)
        ) from error

    def _plain(tag: str) -> str:
        node = root.find(".//" + tag + "/text")
        if node is None:
            return ""
        text = unescape(node.text or "")
        text = re.sub(r"<[^>]+>", " ", text)
        return " ".join(text.split())

    return {tag: _plain(tag) for tag in _PRT_TEXT_TAGS}


def _select_prt_feedback(feedback: Dict[str, str], score: float) -> Optional[str]:
    if score >= 1.0:
        return feedback.get("prtcorrect") or None
    if score <= 0.0:
        return feedback.get("prtincorrect") or None
    return feedback.get("prtpartiallycorrect") or None


def _solution_steps_text(task: dict) -> List[str]:
    steps = [
        step["description"] + (" Formel: " + step["formula"] if step.get("formula") else "")
        for step in task["model_solution"]["solution_steps"]
        if step["description"] or step.get("formula")
    ]
    return steps


def real_cases_from_export(
    export_path: Path,
    task_path: Path,
    function: str,
    hypotheses_path: Optional[Path] = None,
    question_export_path: Optional[Path] = None,
    schema_path: Optional[Path] = None,
    instance_id: Optional[str] = None,
) -> Tuple[List[Case], Dict]:
    """Erfasse reale Versuche deterministisch als Cases (offline).

    Leere Versuche erzeugen keinen Fall (die API lehnt leere Antworten ab);
    sie bleiben im Report sichtbar. Die Auswahl der Kontrollen ist
    deterministisch und im Report dokumentiert.
    """
    task = load_validated_task(task_path, schema_path)
    if function is None or not function.strip():
        raise CorpusError("Funktion fehlt: Parameter --function ist erforderlich")
    function = function.strip()
    if not _FUNCTION_PATTERN.match(function):
        raise CorpusError(
            "Funktion muss mit 'f(x)=' beginnen und einen Ausdruck enthalten: "
            + repr(function)
        )
    template = task.get("question_text_template")
    if template is None:
        raise CorpusError(
            "Task " + str(task_path)
            + " requires question_text_template for real attempts"
        )
    question_text = template.replace("{funktion}", function)

    try:
        export = json.loads(export_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise CorpusError(
            "Invalid attempt export " + str(export_path) + ": " + str(error)
        ) from error
    if not isinstance(export, dict):
        raise CorpusError("Attempt export must be a JSON object: " + str(export_path))
    attempts = export.get("antworten")
    if not isinstance(attempts, list) or not attempts:
        raise CorpusError(
            "Attempt export contains no answers: " + str(export_path)
        )
    declared = export.get("anzahl")
    if isinstance(declared, int) and declared != len(attempts):
        raise CorpusError(
            "Attempt export anzahl ("
            + str(declared) + ") does not match answers ("
            + str(len(attempts)) + "): " + str(export_path)
        )

    if instance_id is None:
        kurs_id = export.get("kurs_id")
        frage = export.get("frage")
        if not isinstance(kurs_id, int) or not isinstance(frage, int):
            raise CorpusError(
                "Attempt export lacks numeric kurs_id/frage for the "
                "default instance_id; pass --instance-id explicitly"
            )
        instance_id = "real-kurs" + str(kurs_id) + "-frage" + str(frage)
    try:
        _require_id(instance_id)
    except ValueError as error:
        raise CorpusError(str(error)) from error

    hypotheses = load_hypotheses(hypotheses_path, task) if hypotheses_path else {}

    feedback_texts: Optional[Dict[str, str]] = None
    if question_export_path is not None:
        feedback_texts = prt_feedback_from_question_export(question_export_path)

    cases: List[Case] = []
    skipped: List[dict] = []
    warnings: List[str] = []
    status_values = set()
    exam_reference: Optional[str] = None
    display_function: Optional[str] = None
    correct_counts = 0
    wrong_counts = 0

    for index, record in enumerate(attempts, start=1):
        if not isinstance(record, dict):
            raise CorpusError(
                "Attempt " + str(index) + " is not an object: " + str(export_path)
            )
        status = record.get("status")
        status_values.add(status if isinstance(status, str) else repr(status))
        raw_answer = record.get("antwort")
        answer = raw_answer if isinstance(raw_answer, str) else ""
        normalized = answer.strip()
        correctness = STATUS_CORRECTNESS.get(status)
        if correctness is None and status != STATUS_EMPTY:
            raise CorpusError(
                "Unbekannter Status im Versuch " + str(index) + ": " + repr(status)
                + " (" + str(export_path) + ")"
            )
        if not normalized:
            skipped.append({
                "attempt_index": index,
                "status": status,
                "antwort": normalized,
                "punkte": record.get("punkte"),
            })
            if correctness is not None:
                warnings.append(
                    "Versuch " + str(index) + ": Status " + str(status)
                    + " mit leerer Antwort; uebersprungen"
                )
            continue
        punkte = record.get("punkte")
        max_punkte = record.get("max_punkte")
        if (not isinstance(punkte, (int, float)) or not isinstance(max_punkte, (int, float))
                or isinstance(punkte, bool) or isinstance(max_punkte, bool)
                or float(max_punkte) <= 0.0):
            raise CorpusError(
                "Versuch " + str(index)
                + ": keine bewertbaren Punkte (punkte=" + repr(punkte)
                + ", max_punkte=" + repr(max_punkte) + ")"
            )
        score = float(punkte) / float(max_punkte)
        if not 0.0 <= score <= 1.0:
            raise CorpusError(
                "Versuch " + str(index) + ": Punktzahl ausserhalb 0..1: "
                + repr(score)
            )
        if correctness is not None and (score >= 1.0) != (correctness == "correct"):
            warnings.append(
                "Versuch " + str(index) + ": Status " + str(status)
                + " passt nicht zur Punktzahl " + repr(score)
            )
        reference = record.get("richtige_antwort")
        if not isinstance(reference, str) or not reference.strip():
            raise CorpusError(
                "Versuch " + str(index) + ": richtige_antwort fehlt"
            )
        if exam_reference is None:
            exam_reference = reference
        elif exam_reference != reference:
            raise CorpusError(
                "Versuch " + str(index)
                + ": gemischte Referenzen im Export (" + repr(exam_reference)
                + " vs. " + repr(reference) + ")"
            )
        display = record.get("funktion")
        if isinstance(display, str) and display.strip():
            if display_function is None:
                display_function = display
            elif display_function != display:
                raise CorpusError(
                    "Versuch " + str(index)
                    + ": gemischte Funktionsdarstellungen im Export"
                )

        hypothesis = None
        if correctness == "incorrect":
            hypothesis = hypotheses.get(normalized)
            if hypothesis is None:
                warnings.append(
                    "Falscher Versuch " + str(index)
                    + " ohne zugeordnete Hypothese: " + repr(normalized)
                )

        case_id = instance_id + "-r" + str(index).zfill(2)
        try:
            case = Case(
                schema_version=SCHEMA_VERSION,
                case_id=case_id,
                readiness="draft",
                tags=["real_attempt"]
                + (["hypothese"] if hypothesis is not None else []),
                task_instance_id=instance_id,
                tutor_context={
                    "question_id": task["question_id"],
                    "question_text": question_text,
                    "student_answer": normalized,
                    "diagnosis_code": None,
                    "diagnosis_source": None,
                    "prt_feedback": (
                        _select_prt_feedback(feedback_texts, score)
                        if feedback_texts else None
                    ),
                    "score": score,
                    "seed": None,
                    "learning_goals": task["learning_goals"],
                    "math_rules": [],
                    "solution_steps": [],
                    "final_answer": None,
                },
                evaluation_only={
                    "instance": {
                        "instance_id": instance_id,
                        "seed": None,
                        "variable": task.get("given_data", {}).get("variable", "x"),
                    },
                    "reference": {
                        "expected_input_validity": "valid",
                        "expected_correctness": correctness,
                        "expected_diagnosis": (
                            hypothesis["expected_diagnosis"]
                            if hypothesis is not None else None
                        ),
                        "final_answer": task["model_solution"]["final_answer"],
                        "equivalent_forms": task["model_solution"].get(
                            "equivalent_forms", []
                        ),
                        "solution_steps": _solution_steps_text(task),
                    },
                    "verification": {
                        "mathematics_status": "pending",
                        "diagnosis_status": "pending",
                    },
                    "provenance": {
                        "response_origin": "real_attempt",
                        "question_export_ref": (
                            _ref(question_export_path)
                            if question_export_path else None
                        ),
                        "instantiated_task_ref": "tasks/" + task_path.name,
                        "prt_test_result_ref": _ref(export_path),
                        "student_attempt_ref": (
                            _ref(export_path) + "#antworten/" + str(index - 1)
                        ),
                    },
                },
            )
        except ValidationError as error:
            raise CorpusError(
                "Invalid case " + case_id + ": " + str(error)
            ) from error
        cases.append(case)
        if correctness == "correct":
            correct_counts += 1
        else:
            wrong_counts += 1

    if exam_reference is None:
        raise CorpusError(
            "Attempt export contains no graded answer: " + str(export_path)
        )
    if display_function is None:
        warnings.append("Export enthaelt keine Funktionsdarstellung (funktion)")

    _attach_frequency_tags(cases)
    controls = _select_controls(cases, hypotheses)

    report = {
        "schema_version": SCHEMA_VERSION,
        "export_path": _ref(export_path),
        "task_ref": "tasks/" + task_path.name,
        "question_export_ref": _ref(question_export_path),
        "hypotheses_ref": _ref(hypotheses_path),
        "function": function,
        "instance_id": instance_id,
        "generated_from": {
            key: export.get(key)
            for key in ("test", "kurs", "kurs_id", "cmid", "frage", "fragename", "erzeugt")
        },
        "counts": {
            "attempts": len(attempts),
            "cases": len(cases),
            "correct": correct_counts,
            "wrong": wrong_counts,
            "skipped_empty": len(skipped),
        },
        "skipped_empty": skipped,
        "warnings": warnings,
        "controls": {
            "rule": (
                "korrekt: erster Versuch je einzigartiger Form "
                "(** und ^ werden als dieselbe Potenz gelesen, Leerzeichen "
                "vereinheitlicht); falsch: erster Versuch je als control "
                "markierter Hypothese"
            ),
            "case_ids": controls,
        },
        "readiness": "draft",
        "response_origin": "real_attempt",
        "mathematics_status": "pending",
        "diagnosis_status": "pending",
        "status_values": sorted(status_values),
        "note": (
            "Reale Versuche sind empirische Daten; keine verifizierte Diagnose. "
            "Der Import fuehrt keinen Live-Verkehr durch."
        ),
    }
    report["reference_audit"] = _reference_audit(
        exam_reference, cases, task
    )
    return cases, report


def _attach_frequency_tags(cases: List[Case]) -> None:
    counts: Dict[str, int] = {}
    for case in cases:
        counts[case.tutor_context.student_answer] = counts.get(
            case.tutor_context.student_answer, 0
        ) + 1
    for case in cases:
        frequency = counts[case.tutor_context.student_answer]
        case.tags.append("haeufigkeit:" + str(frequency))


def _unique_form(answer: str) -> str:
    """Vergleichsform für Kontrollauswahl: ** und ^ bezeichnen dieselbe
    Potenz; Leerzeichen sind Notation. Die gespeicherte Antwort bleibt
    wörtlich erhalten."""
    return answer.replace("**", "^").replace(" ", "")


def _select_controls(
    cases: List[Case], hypotheses: Dict[str, dict]
) -> List[str]:
    """Deterministische Kontrollauswahl (reproduzierbar, dokumentiert)."""
    controls: List[str] = []
    seen_correct_forms = set()
    marked_answers = {
        entry["answer"] for entry in hypotheses.values()
        if entry.get("control") is True
    }
    seen_marked = set()
    for case in cases:
        answer = case.tutor_context.student_answer
        correctness = case.evaluation_only.reference.expected_correctness
        if correctness == "correct":
            form = _unique_form(answer)
            if form not in seen_correct_forms:
                seen_correct_forms.add(form)
                controls.append(case.case_id)
        elif answer in marked_answers and answer not in seen_marked:
            seen_marked.add(answer)
            controls.append(case.case_id)
    return controls


def _reference_audit(
    exam_reference: str, cases: List[Case], task: dict
) -> Dict:
    """Offline-Aequivalenzprobe der Referenzformen (keine Verifikation)."""
    local_reference = task["model_solution"]["final_answer"]
    variable = task.get("given_data", {}).get("variable", "x")
    audit: Dict = {
        "method": "symbolic_equivalence (begrenzt, offline)",
        "note": (
            "Hinweis nur; mathematics_status bleibt pending bis zu einem "
            "unabhaengigen Audit (z. B. STACK-Sandbox)."
        ),
    }
    try:
        import sympy
        audit["tool"] = "sympy " + sympy.__version__
    except Exception:
        audit["tool"] = None

    match, detail = symbolic_equivalence(
        exam_reference, local_reference, variable=variable
    )
    audit["exam_reference_vs_local_reference"] = {
        "exam_reference": exam_reference,
        "local_reference": local_reference,
        "match": match,
        "detail": detail,
    }
    correct_forms = []
    seen = set()
    for case in cases:
        if case.evaluation_only.reference.expected_correctness != "correct":
            continue
        answer = case.tutor_context.student_answer
        if answer in seen:
            continue
        seen.add(answer)
        match, detail = symbolic_equivalence(
            answer, local_reference, variable=variable
        )
        correct_forms.append({
            "answer": answer,
            "match": match,
            "detail": detail,
        })
    audit["correct_forms_vs_local_reference"] = correct_forms
    return audit


def write_real_cases(
    cases: List[Case], output_path: Path, overwrite: bool = False
) -> None:
    """Schreibe Realkorpus-JSONL; nutzt den strikten generischen Serializer."""
    from evaluation.task_cases import write_task_cases

    write_task_cases(cases, output_path, overwrite=overwrite)
