"""Score a generated query against the gold query result."""

import re
from collections import Counter
from collections.abc import Iterator
from decimal import Decimal

from aact_sl.executor import ExecResult

# A string that holds only a number: optional sign, ASCII digits, and an
# optional decimal part. No exponent, thousands separator, or other text.
_PLAIN_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


def results_match(pred_rows: list[tuple], gold_rows: list[tuple]) -> bool:
    """True when both results hold the same content, ignoring formatting.

    - Both results must have the same number of columns.
    - Row order and column order are ignored: the results match when one
      ordering of the predicted columns makes the two row multisets equal.
      Duplicate rows still count.
    - Column names are not part of a row, so they are not compared.
    - int, Decimal, and float compare by numeric value, and so do strings
      that are plain numbers, such as '2020'. Other strings are compared
      after trimming surrounding whitespace; case still matters.
    - Dates and timestamps are compared as they are, never reduced to a
      year, and numbers are never rounded. True is not the number 1.
    """
    predicted = [_normalize_row(row) for row in pred_rows]
    gold = [_normalize_row(row) for row in gold_rows]
    if not predicted or not gold:
        return not predicted and not gold
    width = _width(predicted)
    if width is None or width != _width(gold):
        return False
    gold_counts = Counter(gold)
    for order in _column_orders(predicted, gold, width):
        reordered = Counter(tuple(row[i] for i in order) for row in predicted)
        if reordered == gold_counts:
            return True
    return False


def classify_run(pred: ExecResult, gold: ExecResult) -> str:
    """Label one run as invalid, wrong, or correct.

    invalid means the generated SQL did not execute. wrong means it ran
    but the result was cut off, has a different number of columns, or its
    values differ from the gold result. correct means the values match
    and neither result was cut off.
    """
    if not pred.ok:
        return "invalid"
    if pred.truncated or gold.truncated:
        return "wrong"
    if pred.rows is None or gold.rows is None:
        return "wrong"
    # Rows cannot show the column count of an empty result, so compare the
    # column lists too when both are known.
    if (
        pred.columns is not None
        and gold.columns is not None
        and len(pred.columns) != len(gold.columns)
    ):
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


def _width(rows: list[tuple]) -> int | None:
    """The number of columns, or None when rows have different lengths."""
    widths = {len(row) for row in rows}
    if len(widths) != 1:
        return None
    return widths.pop()


def _column_orders(
    predicted: list[tuple], gold: list[tuple], width: int
) -> Iterator[tuple[int, ...]]:
    """Yield orderings of the predicted columns that could line up with gold.

    order[j] is the predicted column placed at gold position j. Any
    ordering that makes the row multisets equal must put, at each
    position, a predicted column holding the same multiset of values as
    that gold column, so only those columns are tried there.
    """
    pred_columns = [Counter(row[i] for row in predicted) for i in range(width)]
    gold_columns = [Counter(row[j] for row in gold) for j in range(width)]
    candidates = [
        [i for i in range(width) if pred_columns[i] == gold_columns[j]]
        for j in range(width)
    ]
    order: list[int] = []
    used = [False] * width

    def search(position: int) -> Iterator[tuple[int, ...]]:
        if position == width:
            yield tuple(order)
            return
        for i in candidates[position]:
            if used[i]:
                continue
            used[i] = True
            order.append(i)
            yield from search(position + 1)
            order.pop()
            used[i] = False

    yield from search(0)


def _normalize_value(value: object) -> tuple:
    """Return a hashable, tagged form of one value for comparison.

    The tag keeps kinds apart, so True never equals 1 and NULL never
    equals the string 'None'. Numbers become Decimal; a float goes through
    its shortest str() form, so 2018.0 equals 2018 and nothing is rounded.
    bool is a subclass of int, so it is checked first.
    """
    if value is None:
        return ("null",)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, int):
        return ("number", Decimal(value))
    if isinstance(value, float):
        return ("number", Decimal(str(value)))
    if isinstance(value, Decimal):
        return ("number", value)
    if isinstance(value, str):
        text = value.strip()
        if _PLAIN_NUMBER.fullmatch(text):
            return ("number", Decimal(text))
        return ("text", text)
    if isinstance(value, (list, tuple)):
        # PostgreSQL arrays arrive as lists, which cannot be hashed.
        return ("array", tuple(_normalize_value(item) for item in value))
    try:
        hash(value)
    except TypeError:
        return ("other", repr(value))
    # Dates, timestamps, and other types compare as they are.
    return ("other", value)


def _normalize_row(row: tuple) -> tuple:
    return tuple(_normalize_value(value) for value in row)
