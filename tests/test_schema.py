"""Tests for the baseline raw-schema text."""

import re

from aact_sl.executor import run_sql
from aact_sl.schema import CORE_TABLES, raw_schema_text


def _whole_name(name: str) -> re.Pattern[str]:
    """Match a catalog name as a whole identifier, not as part of a longer one."""
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")


def test_core_tables_appear() -> None:
    text = raw_schema_text()
    for name in CORE_TABLES:
        assert _whole_name(name).search(text), name


def test_no_other_ctgov_relation_appears() -> None:
    text = raw_schema_text()
    result = run_sql(
        """
        SELECT c.relname
        FROM pg_catalog.pg_class AS c
        JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname = 'ctgov'
          AND c.relkind IN ('r', 'v', 'm', 'p')
        ORDER BY c.relname
        """
    )
    assert result.ok is True
    assert result.rows is not None
    for (name,) in result.rows:
        if name in CORE_TABLES:
            continue
        assert _whole_name(name).search(text) is None, name
        assert name not in text, name


def test_foreign_key_references_studies() -> None:
    text = raw_schema_text()
    foreign_key_lines = [line for line in text.splitlines() if "FOREIGN KEY" in line]
    assert any("ctgov.studies(nct_id)" in line for line in foreign_key_lines)


def test_two_calls_return_identical_text() -> None:
    assert raw_schema_text() == raw_schema_text()
