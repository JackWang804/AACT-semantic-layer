"""Score a generated query against the gold query result."""

from decimal import Decimal

from aact_sl.executor import ExecResult


def results_match(pred_rows: list[tuple], gold_rows: list[tuple]) -> bool:
    """True when both results hold the same values, ignoring row order.

    Column names are not part of a row, so they are not compared. Numbers
    are compared by value: 1, Decimal("1"), and 1.0 are the same number.
    Duplicate rows still count, because the comparison is a multiset.
    """
    predicted = sorted((_normalize_row(row) for row in pred_rows), key=repr)
    gold = sorted((_normalize_row(row) for row in gold_rows), key=repr)
    return predicted == gold


def classify_run(pred: ExecResult, gold: ExecResult) -> str:
    """Label one run as invalid, wrong, or correct.

    invalid means the generated SQL did not execute. wrong means it ran
    but the result was cut off, or the values differ from the gold result.
    correct means the values match and neither result was cut off.
    """
    if not pred.ok:
        return "invalid"
    if pred.truncated or gold.truncated:
        return "wrong"
    if pred.rows is None or gold.rows is None:
        return "wrong"
    if not results_match(pred.rows, gold.rows):
        return "wrong"
    return "correct"


def majority_correct(statuses: list[str]) -> bool:
    """True when more than half of the runs are correct."""
    if not statuses:
        return False
    correct = sum(status == "correct" for status in statuses)
    return correct * 2 > len(statuses)


def _normalize_value(value: object) -> object:
    """Turn int, Decimal, and float into Decimal. Leave other values alone.

    bool is a subclass of int, so it is handled first and stays a bool.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, Decimal):
        return value
    return value


def _normalize_row(row: tuple) -> tuple:
    return tuple(_normalize_value(value) for value in row)
