"""Run every gold SQL statement in the dev question set."""

import sys
from pathlib import Path

# Let `python scripts/check_gold.py` import the package without installing it.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aact_sl.executor import run_sql
from aact_sl.questions import load_questions


def main() -> None:
    questions = load_questions(str(ROOT / "questions" / "dev_questions.yaml"))
    for question in questions:
        result = run_sql(question["gold_sql"])
        # One line: id, ok, rows, elapsed_ms. Append the error when it failed.
        line = (
            f"{question['id']}  ok={result.ok}  rows={result.rows}  "
            f"elapsed_ms={result.elapsed_ms:.1f}"
        )
        if result.error:
            line += f"  error={result.error}"
        print(line)


if __name__ == "__main__":
    main()
