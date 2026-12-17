"""End-to-end tests of the command-line scripts with the model and database faked.

No API call is made and nothing is written outside pytest's tmp_path.
"""

import sys
from pathlib import Path

import anthropic
import pytest
import yaml

import scripts.ask as ask
import scripts.compare_runs as compare_runs
import scripts.run_baseline as run_baseline
from aact_sl.conditions import Condition
from aact_sl.executor import ExecResult
from aact_sl.llm import LLMResult
from aact_sl.pipeline import Answer
from aact_sl.report import load_runs


def _generation(sql: str) -> LLMResult:
    return LLMResult(raw_text=sql, sql=sql, input_tokens=100, output_tokens=20, latency_ms=5.0,
                     model="claude-sonnet-5-5")


def _rows(rows: list[tuple]) -> ExecResult:
    return ExecResult(ok=True, rows=rows, columns=["n"], error=None, truncated=False, elapsed_ms=1.0)


def test_run_baseline_writes_one_scored_line_per_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "questions").mkdir()
    questions = [
        {"id": "q1", "question": "How many?", "category": "single_table", "gold_sql": "SELECT 1"},
        {"id": "q2", "question": "How many more?", "category": "aggregation", "gold_sql": "SELECT 2"},
    ]
    (tmp_path / "questions" / "dev_questions.yaml").write_text(yaml.safe_dump(questions))
    seen_contexts = []

    def generate(question: str, context: str) -> LLMResult:
        seen_contexts.append(context)
        return _generation("SELECT 1")  # right for q1, wrong for q2

    monkeypatch.setattr(run_baseline, "ROOT", tmp_path)
    monkeypatch.setattr(run_baseline, "CONDITIONS",
                        {"B": Condition("B", "B_semantic_layer", lambda: "LAYER", "semantic")})
    monkeypatch.setattr(run_baseline, "generate_sql", generate)
    monkeypatch.setattr(run_baseline, "run_sql", lambda sql: _rows([(int(sql.split()[-1]),)]))
    monkeypatch.setattr(sys, "argv", ["run_baseline", "--condition", "B", "--split", "dev"])

    run_baseline.main()

    [log] = (tmp_path / "runs").glob("semantic_*.jsonl")
    records = load_runs(log)
    assert len(records) == 6
    assert seen_contexts == ["LAYER"] * 6
    assert {r["condition"] for r in records} == {"B_semantic_layer"}
    assert [r["status"] for r in records] == ["correct"] * 3 + ["wrong"] * 3
    assert records[0]["pred_rows"] == [[1]] and records[0]["gold_rows"] == [[1]]


def test_compare_runs_writes_the_project_report(tmp_path: Path) -> None:
    out = tmp_path / "results.md"
    assert compare_runs.main(["--split", "test", "--out", str(out)]) == 0
    text = out.read_text()
    assert "| Question accuracy (majority of runs correct) | 3/40 (7.5%) | 40/40 (100.0%) |" in text
    assert "## Failure analysis: A (raw schema)" in text


def test_compare_runs_reports_missing_logs(capsys: pytest.CaptureFixture) -> None:
    assert compare_runs.main(["--baseline", "runs/does_not_exist.jsonl"]) == 2
    assert "error:" in capsys.readouterr().err


def test_ask_prints_sql_and_rows(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    def fake_answer(question: str, condition: str) -> Answer:
        return Answer(question, "B_semantic_layer", _generation("SELECT 42 AS n"), _rows([(42,)]))

    monkeypatch.setattr(ask, "answer_question", fake_answer)
    assert ask.main(["How many?"]) == 0
    out = capsys.readouterr().out
    assert "SELECT 42 AS n" in out
    assert "42" in out and "(1 row)" in out


def test_ask_returns_1_when_the_sql_fails(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    failed = ExecResult(ok=False, rows=None, columns=None, error="syntax error", truncated=False, elapsed_ms=1.0)
    monkeypatch.setattr(ask, "answer_question",
                        lambda q, c: Answer(q, "A_raw_schema", _generation("SELEC"), failed))
    assert ask.main(["How many?", "--condition", "A"]) == 1
    assert "SQL error: syntax error" in capsys.readouterr().out


def test_ask_reports_a_failed_model_call(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    def broken(question: str, condition: str) -> Answer:
        raise anthropic.AnthropicError("no credentials")

    monkeypatch.setattr(ask, "answer_question", broken)
    assert ask.main(["How many?"]) == 2
    assert "the model call failed: no credentials" in capsys.readouterr().err
