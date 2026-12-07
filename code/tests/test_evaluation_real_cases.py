"""Offline-Tests für den Realversuch-Importer (evaluation.real_cases)."""

import json
from pathlib import Path

import pytest

from evaluation.corpus import CorpusError, load_cases
from evaluation.real_cases import (
    prt_feedback_from_question_export,
    real_cases_from_export,
    write_real_cases,
)

COS_TASK = Path("tasks") / "ableitung_kettenregel_cos_002.json"
REAL_EXPORT = (
    Path("..") / "docs" / "eval" / "kettenregel_klausur2_wise25_26"
    / "klausur2pz_ce11_frage12_kettenregel.json"
)
REAL_XML = (
    Path("..") / "docs" / "eval" / "kettenregel_klausur2_wise25_26"
    / "quiz-CE11MaSL-222910-9-Ableitung Kettenregel (Kopie)-20261203-0932.xml"
)
REAL_HYPOTHESES = (
    Path("..") / "docs" / "eval" / "kettenregel_klausur2_wise25_26"
    / "hypothesen.json"
)


def _export(tmp_path: Path, records: list, **overrides) -> Path:
    payload = {
        "test": "Test",
        "kurs": "Kurs",
        "kurs_id": 56763,
        "cmid": 2099215,
        "frage": 12,
        "fragename": "Ableitung Kettenregel (Kopie)",
        "erzeugt": "2026-12-03T09:28:04",
        "anzahl": len(records),
        "antworten": records,
    }
    payload.update(overrides)
    path = tmp_path / "export.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _correct(answer: str) -> dict:
    return {
        "versuch_status": "finished",
        "funktion": "\\[ f(x) = {\\cos \\left( x^2+1 \\right)}.\\]",
        "antwort": answer,
        "richtige_antwort": "-(2*x*sin(x^2+1))",
        "status": "Richtig",
        "punkte": 1.0,
        "max_punkte": 1,
    }


def _wrong(answer: str) -> dict:
    return {
        "versuch_status": "finished",
        "funktion": "\\[ f(x) = {\\cos \\left( x^2+1 \\right)}.\\]",
        "antwort": answer,
        "richtige_antwort": "-(2*x*sin(x^2+1))",
        "status": "Falsch",
        "punkte": 0.0,
        "max_punkte": 1,
    }


def _empty() -> dict:
    return {
        "versuch_status": "finished",
        "funktion": "\\[ f(x) = {\\cos \\left( x^2+1 \\right)}.\\]",
        "antwort": "",
        "richtige_antwort": "-(2*x*sin(x^2+1))",
        "status": "Nicht beantwortet",
        "punkte": None,
        "max_punkte": 1,
    }


def _hypotheses(tmp_path: Path, entries: list) -> Path:
    payload = {
        "schema_version": "1.0",
        "status": "hypothesis",
        "entries": entries,
    }
    path = tmp_path / "hypothesen.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _import(tmp_path: Path, records: list, hypotheses=None, **kwargs):
    export_path = _export(tmp_path, records)
    hypotheses_path = None
    if hypotheses is not None:
        hypotheses_path = _hypotheses(tmp_path, hypotheses)
    return real_cases_from_export(
        export_path=export_path,
        task_path=COS_TASK,
        function="f(x)=cos(x^2+1)",
        hypotheses_path=hypotheses_path,
        **kwargs,
    )


def test_counts_scores_and_provenance(tmp_path: Path):
    records = [
        _correct("-2*x*sin(x^2+1)"),
        _correct("-sin(x^2+1)*2*x"),
        _correct("-2*x*sin(x^2+1)"),
        _wrong("-sin(2*x)"),
        _empty(),
    ]
    cases, report = _import(tmp_path, records)
    assert report["counts"] == {
        "attempts": 5, "cases": 4, "correct": 3, "wrong": 1,
        "skipped_empty": 1,
    }
    assert [case.case_id for case in cases] == [
        "real-kurs56763-frage12-r01",
        "real-kurs56763-frage12-r02",
        "real-kurs56763-frage12-r03",
        "real-kurs56763-frage12-r04",
    ]
    correct = cases[0]
    assert correct.tutor_context.score == 1.0
    assert correct.evaluation_only.reference.expected_correctness == "correct"
    assert correct.evaluation_only.reference.expected_diagnosis is None
    wrong = cases[3]
    assert wrong.tutor_context.score == 0.0
    assert wrong.evaluation_only.reference.expected_correctness == "incorrect"
    assert wrong.tutor_context.diagnosis_code is None
    assert wrong.tutor_context.diagnosis_source is None
    provenance = correct.evaluation_only.provenance
    assert provenance.response_origin == "real_attempt"
    assert provenance.instantiated_task_ref == "tasks/ableitung_kettenregel_cos_002.json"
    assert provenance.student_attempt_ref.endswith("#antworten/0")
    assert correct.evaluation_only.verification.mathematics_status == "pending"
    assert correct.tutor_context.prt_feedback is None
    assert "haeufigkeit:2" in cases[0].tags
    assert "haeufigkeit:2" in cases[2].tags
    assert "haeufigkeit:1" in cases[3].tags
    assert report["skipped_empty"][0]["attempt_index"] == 5


def test_question_text_comes_from_template_and_function(tmp_path: Path):
    cases, _report = _import(tmp_path, [_correct("-2*x*sin(x^2+1)")])
    assert cases[0].tutor_context.question_text == (
        "Gegeben ist die Funktion f(x)=cos(x^2+1). Differenzieren Sie f "
        "einmal nach x."
    )
    assert cases[0].tutor_context.learning_goals == [
        "Die Kettenregel auf eine verkettete trigonometrische Funktion anwenden.",
        "Die innere Funktion der Verkettung korrekt ableiten.",
        "Den Faktor aus der inneren Ableitung bei der Kettenregel berücksichtigen.",
    ]


def test_hypotheses_map_to_wrong_answers_only(tmp_path: Path):
    hypotheses = [
        {
            "answer": "-sin(2*x)",
            "expected_diagnosis": "outer_applied_to_inner_derivative",
            "label": "L",
            "expectation": "E",
            "note": None,
        },
    ]
    cases, report = _import(
        tmp_path,
        [
            _correct("-2*x*sin(x^2+1)"),
            _wrong("-sin(2*x)"),
            _wrong("cos(2*x)"),
        ],
        hypotheses=hypotheses,
    )
    wrong = cases[1]
    assert wrong.evaluation_only.reference.expected_diagnosis == (
        "outer_applied_to_inner_derivative"
    )
    assert "hypothese" in wrong.tags
    assert "hypothese" not in cases[0].tags
    assert cases[2].evaluation_only.reference.expected_diagnosis is None
    assert "hypothese" not in cases[2].tags
    assert any("ohne zugeordnete Hypothese" in w for w in report["warnings"])


def test_prt_feedback_from_question_export(tmp_path: Path):
    records = [_correct("-2*x*sin(x^2+1)"), _wrong("-sin(2*x)")]
    cases, _report = _import(
        tmp_path, records, question_export_path=REAL_XML
    )
    assert cases[0].tutor_context.prt_feedback == (
        "Richtige Antwort, gut gemacht!"
    )
    assert cases[1].tutor_context.prt_feedback == "Falsche Antwort."


def test_prt_feedback_xml_parsing():
    feedback = prt_feedback_from_question_export(REAL_XML)
    assert feedback["prtcorrect"] == "Richtige Antwort, gut gemacht!"
    assert feedback["prtincorrect"] == "Falsche Antwort."


def test_control_selection_is_deterministic(tmp_path: Path):
    hypotheses = [
        {"answer": "-sin(2*x)", "expected_diagnosis": "outer_applied_to_inner_derivative", "control": True},
    ]
    records = [
        _correct("-2*x*sin(x^2+1)"),
        _correct("-sin(x^2+1)*2*x"),
        _correct("-2*x*sin(x^2+1)"),
        _wrong("-sin(2*x)"),
        _wrong("-sin(2*x)"),
    ]
    cases, report = _import(tmp_path, records, hypotheses=hypotheses)
    assert report["controls"]["case_ids"] == [
        "real-kurs56763-frage12-r01",
        "real-kurs56763-frage12-r02",
        "real-kurs56763-frage12-r04",
    ]


def test_unknown_status_and_mixed_data_fail(tmp_path: Path):
    record = _correct("-2*x*sin(x^2+1)")
    record["status"] = "Unbekannt"
    with pytest.raises(CorpusError, match="Unbekannter Status"):
        _import(tmp_path, [record])

    with pytest.raises(CorpusError, match="gemischte Referenzen"):
        mixed = _wrong("-sin(2*x)")
        mixed["richtige_antwort"] = "x"
        _import(tmp_path, [_correct("-2*x*sin(x^2+1)"), mixed])

    with pytest.raises(CorpusError, match="gemischte Funktionsdarstellungen"):
        mixed = _correct("-2*x*sin(x^2+1)")
        mixed["funktion"] = "\\[ f(x) = {x}.\\]"
        _import(tmp_path, [_correct("-2*x*sin(x^2+1)"), mixed])

    with pytest.raises(CorpusError, match="anzahl"):
        real_cases_from_export(
            export_path=_export(
                tmp_path, [_correct("-2*x*sin(x^2+1)")], anzahl=5
            ),
            task_path=COS_TASK,
            function="f(x)=cos(x^2+1)",
        )

    with pytest.raises(CorpusError, match="bewertbaren Punkte"):
        broken = _wrong("-sin(2*x)")
        broken["punkte"] = None
        _import(tmp_path, [broken])


def test_function_validation(tmp_path: Path):
    export_path = _export(tmp_path, [_correct("-2*x*sin(x^2+1)")])
    with pytest.raises(CorpusError, match="erforderlich"):
        real_cases_from_export(
            export_path=export_path, task_path=COS_TASK, function="  "
        )
    with pytest.raises(CorpusError, match="f\\(x\\)="):
        real_cases_from_export(
            export_path=export_path, task_path=COS_TASK, function="cos(x^2+1)"
        )


def test_custom_instance_id_and_invalid_id(tmp_path: Path):
    export_path = _export(tmp_path, [_correct("-2*x*sin(x^2+1)")])
    cases, report = real_cases_from_export(
        export_path=export_path,
        task_path=COS_TASK,
        function="f(x)=cos(x^2+1)",
        instance_id="real-klausur2-ws2526",
    )
    assert report["instance_id"] == "real-klausur2-ws2526"
    assert cases[0].case_id == "real-klausur2-ws2526-r01"
    with pytest.raises(CorpusError, match="ID"):
        real_cases_from_export(
            export_path=export_path,
            task_path=COS_TASK,
            function="f(x)=cos(x^2+1)",
            instance_id="bad id",
        )


def test_hypotheses_file_rules(tmp_path: Path):
    export_path = _export(tmp_path, [_wrong("-sin(2*x)")])
    bad_status = _hypotheses(tmp_path, [
        {"answer": "-sin(2*x)", "expected_diagnosis": "sign_error"},
    ])
    bad_status.write_text(
        json.dumps({"schema_version": "1.0", "status": "verified",
                    "entries": [{"answer": "-sin(2*x)"}]}, ensure_ascii=False),
        encoding="utf-8",
    )
    with pytest.raises(CorpusError, match="hypothesis"):
        real_cases_from_export(
            export_path=export_path, task_path=COS_TASK,
            function="f(x)=cos(x^2+1)", hypotheses_path=bad_status,
        )

    duplicate = _hypotheses(tmp_path, [
        {"answer": "-sin(2*x)", "expected_diagnosis": "sign_error"},
        {"answer": "-sin(2*x)", "expected_diagnosis": "sign_error"},
    ])
    with pytest.raises(CorpusError, match="Duplicate"):
        real_cases_from_export(
            export_path=export_path, task_path=COS_TASK,
            function="f(x)=cos(x^2+1)", hypotheses_path=duplicate,
        )

    unknown = _hypotheses(tmp_path, [
        {"answer": "-sin(2*x)", "expected_diagnosis": "nicht_existierend"},
    ])
    with pytest.raises(CorpusError, match="Unknown expected_diagnosis"):
        real_cases_from_export(
            export_path=export_path, task_path=COS_TASK,
            function="f(x)=cos(x^2+1)", hypotheses_path=unknown,
        )


@pytest.mark.skipif(
    not REAL_EXPORT.exists() or not REAL_XML.exists() or not REAL_HYPOTHESES.exists(),
    reason="Reale Klausurdaten liegen nicht im Workspace",
)
def test_real_export_pipeline():
    cases, report = real_cases_from_export(
        export_path=REAL_EXPORT,
        task_path=COS_TASK,
        function="f(x)=cos(x^2+1)",
        hypotheses_path=REAL_HYPOTHESES,
        question_export_path=REAL_XML,
    )
    assert report["counts"] == {
        "attempts": 33, "cases": 31, "correct": 16, "wrong": 15,
        "skipped_empty": 2,
    }
    assert report["counts"]["correct"] + report["counts"]["wrong"] == 31
    assert len({case.case_id for case in cases}) == 31
    assert len(report["controls"]["case_ids"]) == 8
    assert report["skipped_empty"] == [
        {"attempt_index": 17, "status": "Nicht beantwortet", "antwort": "", "punkte": None},
        {"attempt_index": 18, "status": "Nicht beantwortet", "antwort": "", "punkte": None},
    ]
    assert report["warnings"] == []
    every_wrong_mapped = all(
        case.evaluation_only.reference.expected_correctness != "incorrect"
        or case.evaluation_only.reference.expected_diagnosis is not None
        for case in cases
    )
    assert every_wrong_mapped
    scores = {case.case_id: case.tutor_context.score for case in cases}
    assert scores["real-kurs56763-frage12-r01"] == 1.0
    assert scores["real-kurs56763-frage12-r19"] == 0.0
    assert scores["real-kurs56763-frage12-r20"] == 0.0
    assert scores["real-kurs56763-frage12-r33"] == 0.0
    labels = {case.case_id for case in cases if case.case_id.endswith(("-r17", "-r18"))}
    assert labels == set()


def test_write_real_cases_roundtrip(tmp_path: Path):
    cases, _report = _import(
        tmp_path, [_correct("-2*x*sin(x^2+1)"), _wrong("-sin(2*x)")]
    )
    output = tmp_path / "real.jsonl"
    write_real_cases(cases, output)
    loaded = load_cases(output)
    assert [case.case_id for case in loaded] == [case.case_id for case in cases]
    with pytest.raises(FileExistsError):
        write_real_cases(cases, output)
    write_real_cases(cases, output, overwrite=True)
