"""Tests for result comparison. No API calls and no database."""

from datetime import date, datetime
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


# Rule 1: the predicted and gold results must have the same number of columns.


def test_extra_column_does_not_match() -> None:
    assert results_match([(2018, 192, "x")], [(2018, 192)]) is False


def test_missing_column_does_not_match() -> None:
    assert results_match([(192,)], [(2018, 192)]) is False


def test_classify_run_checks_column_count_of_empty_results() -> None:
    gold = _result(True, [], columns=["start_year", "studies"])
    assert classify_run(_result(True, [], columns=["start_year"]), gold) == "wrong"
    assert classify_run(_result(True, [], columns=["y", "n"]), gold) == "correct"


# Rule 2: column order is ignored, but one ordering must work for every row.


def test_column_order_does_not_matter() -> None:
    gold = [(2018, 192), (2019, 221)]
    assert results_match([(192, 2018), (221, 2019)], gold)


def test_three_columns_in_any_order() -> None:
    gold = [("United States", 2018, 50), ("Japan", 2019, 7)]
    assert results_match([(50, "United States", 2018), (7, "Japan", 2019)], gold)


def test_same_column_values_but_rows_broken_apart_do_not_match() -> None:
    # Each predicted column holds the gold values of some gold column,
    # but no single column ordering rebuilds the gold rows.
    assert results_match([(1, 1), (2, 2)], [(1, 2), (2, 1)]) is False


def test_duplicate_rows_still_count() -> None:
    assert results_match([("NCT1",), ("NCT1",)], [("NCT1",)]) is False


def test_empty_results_match_only_each_other() -> None:
    assert results_match([], [])
    assert results_match([], [(1,)]) is False


# Rule 3: int, Decimal, and float compare numerically.


def test_float_and_int_match() -> None:
    assert results_match([(2018.0, 192.0)], [(2018, 192)])


def test_decimal_trailing_zeros_match() -> None:
    assert results_match([(Decimal("2.50"),)], [(2.5,)])


# Rule 4: strings that are plain numbers compare as numbers.


def test_plain_number_string_matches_number() -> None:
    assert results_match([("2020", 5)], [(2020, 5)])
    assert results_match([("-3.50",)], [(Decimal("-3.5"),)])


def test_padded_number_string_matches_number() -> None:
    assert results_match([(" 2020 ",)], [(2020,)])


def test_strings_that_are_not_plain_numbers_stay_text() -> None:
    assert results_match([("2,020",)], [(2020,)]) is False
    assert results_match([("1e3",)], [(1000,)]) is False
    assert results_match([("2020 studies",)], [(2020,)]) is False


# Rule 5: surrounding whitespace in strings is trimmed.


def test_surrounding_whitespace_is_trimmed() -> None:
    assert results_match([("  United States ",)], [("United States",)])


def test_case_and_inner_whitespace_still_matter() -> None:
    assert results_match([("united states",)], [("United States",)]) is False
    assert results_match([("United  States",)], [("United States",)]) is False


# Rule 6: dates and timestamps are not converted to years.


def test_date_does_not_match_year() -> None:
    assert results_match([(date(2018, 1, 1), 192)], [(2018, 192)]) is False


def test_timestamp_does_not_match_year() -> None:
    assert results_match([(datetime(2018, 1, 1), 192)], [(2018, 192)]) is False


def test_equal_dates_match() -> None:
    assert results_match([(date(2024, 3, 1),)], [(date(2024, 3, 1),)])


# Rule 7: numbers are not rounded.


def test_numbers_are_not_rounded() -> None:
    assert results_match([(Decimal("12.3333"),)], [(Decimal("12.33"),)]) is False
    assert results_match([(0.1 + 0.2,)], [(Decimal("0.3"),)]) is False


# Values of different kinds never match.


def test_bool_and_null_are_not_numbers_or_text() -> None:
    assert results_match([(True,)], [(1,)]) is False
    assert results_match([(None,)], [("None",)]) is False
    assert results_match([(None,)], [(None,)])
