"""Run every gold SQL statement in the dev or test question set (read-only, no API)."""

import argparse
import sys
from pathlib import Path

# Let `python scripts/check_gold.py` import the package without installing it.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aact_sl.executor import run_sql
from aact_sl.questions import load_questions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    args = parser.parse_args()
    questions = load_questions(ROOT / "questions" / f"{args.split}_questions.yaml")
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
