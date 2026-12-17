"""Tests for the conditions and the one-question pipeline. No database or API:
the model call and the SQL runner are replaced by fakes."""

import pytest

from aact_sl.conditions import CONDITIONS, get_condition
from aact_sl.executor import ExecResult
from aact_sl.llm import LLMResult
from aact_sl.pipeline import answer_question, format_result
from aact_sl.semantic_layer import semantic_layer_text


def fake_generation(sql: str = "SELECT 1") -> LLMResult:
    return LLMResult(raw_text=sql, sql=sql, input_tokens=10, output_tokens=5, latency_ms=12.0, model="fake")


def ok_result(columns: list[str], rows: list[tuple], truncated: bool = False) -> ExecResult:
    return ExecResult(ok=True, rows=rows, columns=columns, error=None, truncated=truncated, elapsed_ms=3.0)


def test_conditions_registry() -> None:
    assert sorted(CONDITIONS) == ["A", "B"]
    assert (CONDITIONS["A"].name, CONDITIONS["A"].file_prefix) == ("A_raw_schema", "baseline")
    assert (CONDITIONS["B"].name, CONDITIONS["B"].file_prefix) == ("B_semantic_layer", "semantic")
    with pytest.raises(ValueError, match="unknown condition 'C'"):
        get_condition("C")


def test_answer_question_wires_context_model_and_runner() -> None:
    calls = {}

    def generate(question: str, context: str) -> LLMResult:
        calls["generate"] = (question, context)
        return fake_generation("SELECT 42")

    def execute(sql: str) -> ExecResult:
        calls["execute"] = sql
        return ok_result(["n"], [(42,)])

    answer = answer_question("  How many?  ", "B", context="CTX", generate=generate, execute=execute)
    assert calls == {"generate": ("How many?", "CTX"), "execute": "SELECT 42"}
    assert answer.question == "How many?"
    assert answer.condition == "B_semantic_layer"
    assert answer.sql == "SELECT 42"
    assert answer.result.rows == [(42,)]


def test_condition_b_uses_the_semantic_layer_by_default() -> None:
    seen = {}

    def generate(question: str, context: str) -> LLMResult:
        seen["context"] = context
        return fake_generation()

    answer_question("How many?", "B", generate=generate, execute=lambda sql: ok_result(["x"], [(1,)]))
    assert seen["context"] == semantic_layer_text()


@pytest.mark.parametrize("question", ["", "   ", None])
def test_empty_question_is_rejected_before_any_call(question) -> None:
    def fail(*args):
        raise AssertionError("must not be called")

    with pytest.raises(ValueError, match="empty"):
        answer_question(question, generate=fail, execute=fail)


def test_unknown_condition_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown condition"):
        answer_question("How many?", "Z", generate=lambda q, c: fake_generation(), execute=lambda s: None)


def test_format_result_table_nulls_and_row_limit() -> None:
    result = ok_result(["year", "trials"], [(2024, 3), (2025, None), (2026, 10)])
    text = format_result(result, max_rows=2)
    lines = text.splitlines()
    assert lines[0] == "year | trials"
    assert lines[2] == "2024 | 3     "
    assert lines[3] == "2025 | NULL  "
    assert lines[-1] == "(3 rows; 1 not shown)"


def test_format_result_error_and_truncation() -> None:
    error = ExecResult(ok=False, rows=None, columns=None, error="syntax error", truncated=False, elapsed_ms=1.0)
    assert format_result(error) == "SQL error: syntax error"
    truncated = ok_result(["n"], [(1,)], truncated=True)
    assert format_result(truncated).splitlines()[-1] == "(first 1 row of a longer result)"
