"""Answer one new question end to end: context, then SQL, then rows.

scripts/run_baseline.py scores the fixed question sets; this module is the
same path for a single question nobody has written gold SQL for. The model
call and the SQL runner can be replaced, which lets tests run without the
API or the database.
"""

from collections.abc import Callable
from dataclasses import dataclass

from aact_sl.conditions import get_condition
from aact_sl.executor import ExecResult, run_sql
from aact_sl.llm import LLMResult, generate_sql


@dataclass
class Answer:
    question: str
    condition: str
    generation: LLMResult
    result: ExecResult

    @property
    def sql(self) -> str:
        return self.generation.sql


def answer_question(
    question: str,
    condition: str = "B",
    *,
    context: str | None = None,
    generate: Callable[[str, str], LLMResult] = generate_sql,
    execute: Callable[[str], ExecResult] = run_sql,
) -> Answer:
    """Generate SQL for the question under condition "A" or "B" and run it read-only.

    context overrides the condition's own context text. An empty question or
    an unknown condition raises ValueError before any call is made. A query
    the database rejects is returned in result (ok=False), not raised.
    """
    text = question.strip() if isinstance(question, str) else ""
    if not text:
        raise ValueError("the question is empty")
    chosen = get_condition(condition)
    generation = generate(text, chosen.context() if context is None else context)
    return Answer(text, chosen.name, generation, execute(generation.sql))


def format_result(result: ExecResult, max_rows: int = 20) -> str:
    """A plain-text table of the first max_rows rows, or the database error."""
    if not result.ok:
        return f"SQL error: {result.error}"
    columns = result.columns or []
    rows = result.rows or []
    shown = [["NULL" if value is None else str(value) for value in row] for row in rows[:max_rows]]
    widths = [len(name) for name in columns]
    for row in shown:
        widths = [max(width, len(cell)) for width, cell in zip(widths, row)]
    lines = [
        " | ".join(name.ljust(width) for name, width in zip(columns, widths)),
        "-+-".join("-" * width for width in widths),
    ]
    lines += [" | ".join(cell.ljust(width) for cell, width in zip(row, widths)) for row in shown]
    hidden = len(rows) - len(shown)
    count = f"{len(rows)} row{'s' if len(rows) != 1 else ''}"
    if result.truncated:
        count = f"first {count} of a longer result"
    footer = f"({count}" + (f"; {hidden} not shown" if hidden > 0 else "") + ")"
    return "\n".join(lines + [footer])
