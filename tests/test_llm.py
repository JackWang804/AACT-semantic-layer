"""Tests for SQL extraction, prompt building and the model call. These do not call the API."""

from types import SimpleNamespace

import pytest

import aact_sl.llm as llm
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


# generate_sql with the Anthropic client replaced by a fake. No API call.


class _FakeMessages:
    def __init__(self, outcomes: list) -> None:
        self.outcomes = outcomes
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _response(text: str) -> SimpleNamespace:
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=123, output_tokens=45),
        model="claude-sonnet-5-5",
    )


def _install_fake(monkeypatch: pytest.MonkeyPatch, outcomes: list) -> _FakeMessages:
    messages = _FakeMessages(outcomes)
    monkeypatch.setattr(llm.anthropic, "Anthropic", lambda **kwargs: SimpleNamespace(messages=messages))
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)
    return messages


def test_generate_sql_sends_the_shared_prompt_and_returns_the_sql(monkeypatch: pytest.MonkeyPatch) -> None:
    messages = _install_fake(monkeypatch, [_response("```sql\nSELECT 7\n```")])
    result = llm.generate_sql("How many?", "CTX")

    assert result.sql == "SELECT 7"
    assert (result.input_tokens, result.output_tokens, result.model) == (123, 45, "claude-sonnet-5-5")
    assert result.latency_ms >= 0
    [call] = messages.calls
    system, expected = build_messages("How many?", "CTX")
    assert call["model"] == llm.MODEL
    assert call["system"] == system
    assert call["messages"] == expected


def test_transient_errors_are_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_TRANSIENT_ERRORS", (ConnectionError,))
    messages = _install_fake(monkeypatch, [ConnectionError(), ConnectionError(), _response("SELECT 1")])
    assert llm.generate_sql("q", "c").sql == "SELECT 1"
    assert len(messages.calls) == 3


def test_retries_stop_after_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_TRANSIENT_ERRORS", (ConnectionError,))
    messages = _install_fake(monkeypatch, [ConnectionError()] * (llm._MAX_RETRIES + 1))
    with pytest.raises(ConnectionError):
        llm.generate_sql("q", "c")
    assert len(messages.calls) == llm._MAX_RETRIES + 1


def test_other_errors_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_TRANSIENT_ERRORS", (ConnectionError,))
    messages = _install_fake(monkeypatch, [ValueError("bad request")])
    with pytest.raises(ValueError):
        llm.generate_sql("q", "c")
    assert len(messages.calls) == 1
