"""Tests for run-log summaries and the A-vs-B comparison. No database or API."""

import json
from pathlib import Path

import pytest

from aact_sl.report import (
    RunLogError,
    compare_markdown,
    latest_run_file,
    load_runs,
    normalize_sql,
    run_cost_usd,
    statuses_by_question,
    summarize,
)

ROOT = Path(__file__).resolve().parents[1]


def rec(qid: str, run: int, status: str, *, category: str = "aggregation", sql: str = "SELECT 1",
        inp: int = 1000, out: int = 100, latency: float = 1000.0, model: str = "claude-sonnet-5-5") -> dict:
    return {
        "question_id": qid, "category": category, "run_index": run, "generated_sql": sql,
        "status": status, "input_tokens": inp, "output_tokens": out, "latency_ms": latency,
        "model": model, "condition": "X",
    }


RECORDS = [
    rec("q1", 1, "correct"), rec("q1", 2, "correct"), rec("q1", 3, "wrong"),
    rec("q2", 1, "wrong", category="multi_table"), rec("q2", 2, "invalid", category="multi_table"),
    rec("q2", 3, "correct", category="multi_table"),
]


def test_summarize_counts_questions_runs_and_validity() -> None:
    s = summarize(RECORDS)
    assert (s.questions, s.runs) == (2, 6)
    assert s.question_hits == 1  # q1 is 2/3 correct, q2 only 1/3
    assert s.run_hits == 3
    assert s.valid_runs == 5
    assert s.by_category == {"aggregation": (1, 1), "multi_table": (0, 1)}
    assert s.question_accuracy == 0.5
    assert s.exact_match_runs is None


def test_summarize_tokens_cost_and_latency() -> None:
    records = [rec("q1", i + 1, "correct", latency=float(ms)) for i, ms in enumerate(range(100, 1001, 100))]
    s = summarize(records)
    assert s.mean_input_tokens == 1000
    assert s.median_latency_ms == pytest.approx(550)
    assert s.p90_latency_ms == pytest.approx(910)
    # 1000 input tokens at $2/M plus 100 output tokens at $10/M, ten runs.
    assert s.total_cost_usd == pytest.approx(10 * 0.003)
    assert s.cost_per_correct_run_usd == pytest.approx(0.003)


def test_unknown_model_has_no_cost() -> None:
    assert run_cost_usd(rec("q1", 1, "correct", model="some-other-model")) is None
    assert summarize([rec("q1", 1, "correct", model="some-other-model")]).total_cost_usd is None


def test_exact_match_ignores_case_whitespace_and_final_semicolon() -> None:
    assert normalize_sql("  SELECT  COUNT(*)\nFROM t ; ") == "select count(*) from t"
    records = [rec("q1", 1, "correct", sql="select count(*) from t;"), rec("q1", 2, "correct", sql="SELECT 2")]
    assert summarize(records, {"q1": "SELECT COUNT(*)\n  FROM t"}).exact_match_runs == 1


def test_statuses_follow_run_index_order() -> None:
    records = [rec("q1", 3, "wrong"), rec("q1", 1, "correct"), rec("q1", 2, "invalid")]
    assert statuses_by_question(records) == {"q1": ["correct", "invalid", "wrong"]}


def test_compare_markdown_tables() -> None:
    proposed = [rec(r["question_id"], r["run_index"], "correct", category=r["category"]) for r in RECORDS]
    text = compare_markdown(RECORDS, proposed)
    assert "| Question accuracy (majority of runs correct) | 1/2 (50.0%) | 2/2 (100.0%) |" in text
    assert "| Valid SQL (executed without error) | 5/6 (83.3%) | 6/6 (100.0%) |" in text
    assert "| q1 | aggregation | ✓✓✗ | ✓✓✓ |" in text
    assert "| q2 | multi_table | ✗!✓ | ✓✓✓ |" in text


def test_compare_rejects_logs_with_different_questions() -> None:
    with pytest.raises(ValueError, match="different questions: q2"):
        compare_markdown(RECORDS, [rec("q1", 1, "correct")])


def test_latest_run_file_picks_newest_for_prefix_and_split(tmp_path: Path) -> None:
    for name in [
        "baseline_20261118T150301.jsonl", "baseline_20261208T195855.jsonl",
        "baseline_test_20261216T140336.jsonl", "semantic_20261216T133127.jsonl", "notes.jsonl",
    ]:
        (tmp_path / name).write_text("{}\n")
    assert latest_run_file(tmp_path, "baseline", "dev").name == "baseline_20261208T195855.jsonl"
    assert latest_run_file(tmp_path, "baseline", "test").name == "baseline_test_20261216T140336.jsonl"
    with pytest.raises(FileNotFoundError, match="'semantic' log for split 'test'"):
        latest_run_file(tmp_path, "semantic", "test")


def test_load_runs_reports_bad_lines(tmp_path: Path) -> None:
    good = json.dumps(rec("q1", 1, "correct"))
    path = tmp_path / "log.jsonl"
    path.write_text(good + "\n{not json\n")
    with pytest.raises(RunLogError, match=r"log.jsonl:2: not valid JSON"):
        load_runs(path)
    path.write_text(json.dumps({"question_id": "q1"}) + "\n")
    with pytest.raises(RunLogError, match="missing category, run_index, generated_sql, status"):
        load_runs(path)
    path.write_text("\n")
    with pytest.raises(RunLogError, match="no runs"):
        load_runs(path)


def test_project_test_logs_reproduce_reported_scores() -> None:
    a = summarize(load_runs(latest_run_file(ROOT / "runs", "baseline", "test")))
    b = summarize(load_runs(latest_run_file(ROOT / "runs", "semantic", "test")))
    assert (a.question_hits, a.questions, a.run_hits) == (3, 40, 11)
    assert (b.question_hits, b.questions, b.run_hits) == (40, 40, 120)
