"""Generate SQL for question q01 and compare it with the gold query."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aact_sl.executor import ExecResult, run_sql
from aact_sl.llm import generate_sql
from aact_sl.questions import load_questions
from aact_sl.schema import raw_schema_text


def _format_result(result: ExecResult) -> str:
    return (
        f"ok={result.ok}  rows={result.rows}  columns={result.columns}  "
        f"error={result.error}  truncated={result.truncated}  "
        f"elapsed_ms={result.elapsed_ms:.1f}"
    )


def main() -> None:
    questions = load_questions(str(ROOT / "questions" / "dev_questions.yaml"))
    question = next(item for item in questions if item["id"] == "q01")
    generated = generate_sql(question["question"], raw_schema_text())
    generated_run = run_sql(generated.sql)
    gold_run = run_sql(question["gold_sql"])

    print(generated.sql)
    print(f"input_tokens: {generated.input_tokens}")
    print(f"output_tokens: {generated.output_tokens}")
    print(f"latency_ms: {generated.latency_ms:.1f}")
    print(f"model: {generated.model}")
    print(f"generated_sql: {_format_result(generated_run)}")
    print(f"gold_sql: {_format_result(gold_run)}")


if __name__ == "__main__":
    main()
