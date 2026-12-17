"""Ask one new question in plain English; print the generated SQL and its result.

This makes one Anthropic API call (ANTHROPIC_API_KEY must be set) and runs
the SQL in a read-only transaction against the local AACT database.

    python -m scripts.ask "How many Phase 3 Alzheimer's disease trials started in 2024?"
    python -m scripts.ask "How many observational studies are there?" --condition A
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import anthropic
import psycopg

from aact_sl.conditions import CONDITIONS
from aact_sl.pipeline import answer_question, format_result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question", help="the question, in quotes")
    parser.add_argument("--condition", choices=sorted(CONDITIONS), default="B",
                        help="A = raw schema, B = semantic layer (default)")
    parser.add_argument("--max-rows", type=int, default=20, help="rows to print (default 20)")
    args = parser.parse_args(argv)
    if args.max_rows < 1:
        parser.error("--max-rows must be at least 1")

    try:
        answer = answer_question(args.question, args.condition)
    except ValueError as exc:
        parser.error(str(exc))
    except psycopg.OperationalError as exc:
        print(f"error: cannot reach the database (set AACT_DSN if it is not 'dbname=aact'): {exc}",
              file=sys.stderr)
        return 2
    except anthropic.AnthropicError as exc:
        print(f"error: the model call failed: {exc}", file=sys.stderr)
        return 2

    generation = answer.generation
    print(f"Condition: {answer.condition}")
    print(f"SQL:\n{answer.sql}\n")
    print(format_result(answer.result, args.max_rows))
    print(
        f"\nmodel {generation.model}, {generation.input_tokens} input / "
        f"{generation.output_tokens} output tokens, {generation.latency_ms:.0f} ms model time, "
        f"{answer.result.elapsed_ms:.0f} ms query time"
    )
    return 0 if answer.result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
