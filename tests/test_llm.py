"""Tests for SQL extraction and prompt building. These do not call the API."""

from aact_sl.llm import extract_sql
from aact_sl.prompts import SYSTEM_PROMPT, build_messages


def test_extract_sql_from_sql_fence() -> None:
    text = "```sql\nSELECT 1\n```"
    assert extract_sql(text) == "SELECT 1"


def test_extract_sql_from_plain_fence() -> None:
    text = "```\nSELECT 2\n```"
    assert extract_sql(text) == "SELECT 2"


def test_extract_sql_without_fence() -> None:
    assert extract_sql("  SELECT 3  ") == "SELECT 3"


def test_extract_sql_keeps_explanation_inside_the_fence() -> None:
    # The explanation sits inside the first fence, after the SQL.
    # Prose outside that fence is not part of the result.
    text = (
        "Here is the query.\n"
        "```sql\n"
        "SELECT 4\n"
        "This query returns one row.\n"
        "```\n"
        "I hope this helps."
    )
    assert extract_sql(text) == "SELECT 4\nThis query returns one row."


def test_build_messages_uses_one_system_prompt() -> None:
    system_a, messages_a = build_messages("How many studies?", "CREATE TABLE studies (nct_id text)")
    system_b, messages_b = build_messages("How many trials?", "CREATE TABLE other (id int)")

    assert system_a == SYSTEM_PROMPT
    assert system_b == SYSTEM_PROMPT
    assert system_a == system_b

    assert messages_a == [
        {
            "role": "user",
            "content": "Schema:\nCREATE TABLE studies (nct_id text)\n\nQuestion: How many studies?",
        }
    ]
    assert "CREATE TABLE other (id int)" in messages_b[0]["content"]
    assert "How many trials?" in messages_b[0]["content"]
