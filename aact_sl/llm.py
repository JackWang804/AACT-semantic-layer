"""Ask Claude for one PostgreSQL SELECT statement."""

import re
import time
from dataclasses import dataclass

import anthropic

from aact_sl.prompts import build_messages

MODEL = "claude-sonnet-5-5"

# First request, then at most this many retries. Backoff is 1s, 2s, 4s.
_MAX_RETRIES = 3
_TRANSIENT_ERRORS = (
    anthropic.RateLimitError,
    anthropic.OverloadedError,
    anthropic.APIConnectionError,
)

# Opening fence, optional language tag, then the body up to the next fence.
_FENCE = re.compile(
    r"```(?:[ \t]*[A-Za-z0-9_+-]+)?[ \t]*\n?(.*?)```",
    re.DOTALL,
)


@dataclass
class LLMResult:
    """One model response, plus the SQL pulled out of it.

    model is the id the API reported, which may be more specific than
    the id we requested. latency_ms covers the call, including retries.
    """

    raw_text: str
    sql: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    model: str


def extract_sql(text: str) -> str:
    """Return the first fenced code block, or the whole text if there is none."""
    match = _FENCE.search(text)
    if match is None:
        return text.strip()
    return match.group(1).strip()


def generate_sql(question: str, context: str, max_tokens: int = 1024) -> LLMResult:
    """Send the question and schema to Claude and return the extracted SQL.

    The API key is read by the SDK from ANTHROPIC_API_KEY. Sampling and
    thinking parameters are left unset. A transient failure is retried;
    any remaining failure is raised so the run stops.
    """
    system, messages = build_messages(question, context)
    # max_retries=0 keeps the SDK from retrying on top of our own loop.
    client = anthropic.Anthropic(max_retries=0)
    started = time.perf_counter()
    response = _create_message(client, system, messages, max_tokens)
    raw_text = _text_from_response(response)
    return LLMResult(
        raw_text=raw_text,
        sql=extract_sql(raw_text),
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        latency_ms=(time.perf_counter() - started) * 1000.0,
        model=response.model,
    )


def _create_message(client: anthropic.Anthropic, system: str, messages: list[dict], max_tokens: int):
    """Call the Messages API. Retry rate limits, overloads, and connection errors."""
    for attempt in range(_MAX_RETRIES + 1):
        try:
            return client.messages.create(
                model=MODEL,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
            )
        except _TRANSIENT_ERRORS:
            if attempt == _MAX_RETRIES:
                raise
            time.sleep(2**attempt)
    raise RuntimeError("unreachable")


def _text_from_response(response: anthropic.types.Message) -> str:
    """Join the text blocks. Thinking blocks are not part of the SQL answer."""
    parts: list[str] = []
    for block in response.content:
        if block.type == "text":
            parts.append(block.text)
    return "".join(parts)
