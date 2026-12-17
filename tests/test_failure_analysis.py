"""Tests for the definition-based failure analysis. No database or API."""

import json
from pathlib import Path

from aact_sl.failure_analysis import analyze, breakdown_markdown, missed_definitions, required_definitions
from aact_sl.questions import load_questions

ROOT = Path(__file__).resolve().parents[1]

GOLD = """
SELECT COUNT(DISTINCT s.nct_id) FROM ctgov.studies s
JOIN ctgov.sponsors sp ON sp.nct_id = s.nct_id AND sp.lead_or_collaborator = 'lead'
WHERE s.study_type = 'INTERVENTIONAL' AND s.start_date_type = 'ACTUAL'
  AND s.phase IN ('PHASE3', 'PHASE2/PHASE3') AND s.overall_status = 'TERMINATED'
"""


def test_required_definitions_read_the_gold_sql() -> None:
    assert required_definitions(GOLD) == ["trial", "started", "phase_3_mixed", "lead_sponsor", "terminated"]


def test_nothing_missed_when_all_literals_present() -> None:
    assert missed_definitions(GOLD, GOLD) == []


def test_values_are_case_sensitive_but_column_names_are_not() -> None:
    generated = GOLD.replace("'TERMINATED'", "'Terminated'").replace("s.study_type", "S.STUDY_TYPE")
    assert missed_definitions(generated, GOLD) == ["terminated"]


def test_in_lists_count_as_present() -> None:
    gold = "WHERE lead_or_collaborator = 'lead' AND overall_status = 'RECRUITING'"
    generated = "WHERE lead_or_collaborator IN ('lead') AND overall_status IN ('ACTIVE', 'RECRUITING')"
    assert missed_definitions(generated, gold) == []


def test_missing_mixed_phase_and_start_type_are_reported() -> None:
    generated = "SELECT COUNT(*) FROM ctgov.studies s WHERE s.phase = 'PHASE3' AND s.study_type = 'INTERVENTIONAL'"
    assert missed_definitions(generated, GOLD) == ["started", "phase_3_mixed", "lead_sponsor", "terminated"]


def test_alzheimers_sources_accept_equivalent_forms() -> None:
    gold = ("downcase_mesh_term = 'alzheimer disease' UNION SELECT nct_id FROM ctgov.conditions "
            "WHERE downcase_name LIKE '%alzheimer%'")
    generated = "mesh_term = 'Alzheimer Disease' OR lower(c.name) like '%alzheimer%'"
    assert required_definitions(gold) == ["alzheimers_mesh", "alzheimers_free_text"]
    assert missed_definitions(generated, gold) == []
    assert missed_definitions("mesh_term LIKE '%alzheimer%'", gold) == ["alzheimers_mesh", "alzheimers_free_text"]


def _record(qid: str, run: int, status: str, sql: str, pred=None, gold=None, error=None) -> dict:
    return {"question_id": qid, "run_index": run, "status": status, "generated_sql": sql,
            "pred_rows": pred, "gold_rows": gold, "error": error}


def test_analyze_counts_failures_shapes_and_examples() -> None:
    questions = {
        "q1": {"question": "How many terminated Phase 3 trials?", "gold_sql": GOLD},
        "q2": {"question": "How many studies?", "gold_sql": "SELECT COUNT(*) FROM ctgov.studies"},
    }
    no_start = GOLD.replace("AND s.start_date_type = 'ACTUAL'", "")
    records = [
        _record("q1", 1, "correct", GOLD, [[5]], [[5]]),
        _record("q1", 2, "wrong", no_start, [[7, 1]], [[5]]),
        _record("q1", 3, "invalid", no_start, None, [[5]], "ERROR: column x does not exist\nLINE 1"),
        _record("q2", 1, "wrong", "SELECT COUNT(*) FROM ctgov.studies WHERE 1=0", [[0]], [[9]]),
    ]
    b = analyze(records, questions)
    assert (b.runs, b.failed, b.invalid) == (4, 3, 1)
    assert b.failed_with_miss == 2
    assert b.only_miss["started"] == 2
    assert b.needed["started"] == 3
    assert b.shape_mismatch == 1
    assert b.unexplained == [("q2", 1)]
    assert b.invalid_errors == {"ERROR: column x does not exist": 1}
    assert [e["question_id"] for e in b.examples] == ["q1"]

    text = breakdown_markdown(b, "Failure analysis")
    assert "- Failed runs: 3 of 4 (2 wrong result, 1 SQL error)." in text
    assert "| started: start_date_type = 'ACTUAL' | 3 | 2 | 2 |" in text
    assert "q2 run 1" in text


def test_markdown_without_failures() -> None:
    questions = {"q1": {"question": "?", "gold_sql": GOLD}}
    text = breakdown_markdown(analyze([_record("q1", 1, "correct", GOLD)], questions), "B")
    assert "No failed runs out of 1." in text


def test_project_baseline_failures_all_miss_a_definition() -> None:
    questions = {q["id"]: q for q in load_questions(ROOT / "questions" / "test_questions.yaml")}
    path = ROOT / "runs" / "baseline_test_20261216T140336.jsonl"
    records = [json.loads(line) for line in path.read_text().splitlines()]
    b = analyze(records, questions)
    assert (b.failed, b.failed_with_miss, b.invalid) == (109, 109, 3)
