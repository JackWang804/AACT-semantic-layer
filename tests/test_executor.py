"""Tests for aact_sl.executor.run_sql against the local aact database."""

from aact_sl.executor import run_sql


def test_count_studies_returns_one_value() -> None:
    result = run_sql("SELECT COUNT(*) FROM ctgov.studies")
    assert result.ok is True
    assert result.error is None
    assert result.truncated is False
    assert result.rows is not None
    assert len(result.rows) == 1
    assert len(result.rows[0]) == 1


def test_syntax_error_is_returned() -> None:
    result = run_sql("SELECT FROM")
    assert result.ok is False
    assert result.rows is None
    assert result.error


def test_write_is_rejected() -> None:
    # WHERE false matches nothing, so this changes no row even if
    # the read-only protection failed.
    result = run_sql(
        "UPDATE ctgov.studies SET nct_id = nct_id WHERE false"
    )
    assert result.ok is False
    assert result.error


def test_statement_timeout() -> None:
    result = run_sql("SELECT pg_sleep(2)", timeout_s=0.5)
    assert result.ok is False
    assert result.error


def test_max_rows_truncates() -> None:
    result = run_sql("SELECT generate_series(1, 20)", max_rows=5)
    assert result.ok is True
    assert result.truncated is True
    assert result.rows == [(1,), (2,), (3,), (4,), (5,)]
