"""The two experimental conditions and the context text each one sends.

Both conditions use the same system prompt and the same model (see
prompts.py and llm.py). They differ only in this context string.
"""

from collections.abc import Callable
from dataclasses import dataclass

from aact_sl.schema import raw_schema_text
from aact_sl.semantic_layer import semantic_layer_text


@dataclass(frozen=True)
class Condition:
    """name is written into run logs; file_prefix names the log files."""

    key: str
    name: str
    context: Callable[[], str]
    file_prefix: str


CONDITIONS: dict[str, Condition] = {
    "A": Condition("A", "A_raw_schema", raw_schema_text, "baseline"),
    "B": Condition("B", "B_semantic_layer", semantic_layer_text, "semantic"),
}


def get_condition(key: str) -> Condition:
    """Return the condition for "A" or "B", or raise ValueError."""
    try:
        return CONDITIONS[key]
    except KeyError:
        allowed = ", ".join(sorted(CONDITIONS))
        raise ValueError(f"unknown condition {key!r} (allowed: {allowed})") from None
