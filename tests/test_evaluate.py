"""Tests for result comparison. No API calls and no database."""

from decimal import Decimal

from aact_sl.evaluate import classify_run, majority_correct, results_match
from aact_sl.executor import ExecResult


def _result(
    ok: bool,
    rows: list[tuple] | None,
    truncated: bool = False,
    columns: list[str] | None = None,
) -> ExecResult:
    return ExecResult(
        ok=ok,
        rows=rows,
        columns=columns,
        error=None if ok else "sql error",
        truncated=truncated,
        elapsed_ms=0.0,
    )


def test_row_order_does_not_matter() -> None:
    assert results_match([(1, "a"), (2, "b")], [(2, "b"), (1, "a")])


def test_int_and_decimal_match() -> None:
    assert results_match([(1,), (2,)], [(Decimal("1"),), (Decimal("2.0"),)])


def test_different_values_do_not_match() -> None:
    assert results_match([(1,)], [(2,)]) is False


def test_classify_run_labels() -> None:
    gold = _result(True, [(1,)], columns=["studies"])
    assert classify_run(_result(False, None), gold) == "invalid"
    assert classify_run(_result(True, [(9,)]), gold) == "wrong"
    assert classify_run(_result(True, [(1,)], truncated=True), gold) == "wrong"
    assert classify_run(_result(True, [(1,)]), _result(True, [(1,)], truncated=True)) == "wrong"
    # Column names differ. Only the values are compared.
    assert classify_run(_result(True, [(1,)], columns=["n"]), gold) == "correct"


def test_majority_correct() -> None:
    assert majority_correct(["correct", "correct", "wrong"]) is True
    assert majority_correct(["correct", "wrong", "invalid"]) is False
