"""Run one condition (A raw schema or B semantic layer) on the dev or test split.

Each question gets 3 generations. Every run is scored against the gold SQL
and written as one JSON line to runs/<prefix>[_test]_<timestamp>.jsonl.
This calls the Anthropic API: 3 calls per question.
"""

import argparse
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aact_sl.conditions import CONDITIONS
from aact_sl.evaluate import classify_run, majority_correct
from aact_sl.executor import run_sql
from aact_sl.llm import generate_sql
from aact_sl.questions import load_questions

RUNS_PER_QUESTION = 3


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--condition", choices=sorted(CONDITIONS), default="A")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    args = parser.parse_args()
    questions = load_questions(str(ROOT / "questions" / f"{args.split}_questions.yaml"))
    condition = CONDITIONS[args.condition]
    condition_name, file_prefix = condition.name, condition.file_prefix
    # The context does not change between questions or runs.
    context = condition.context()
    runs_dir = ROOT / "runs"
    runs_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    split_tag = "" if args.split == "dev" else f"_{args.split}"
    out_path = runs_dir / f"{file_prefix}{split_tag}_{stamp}.jsonl"

    question_rows: list[dict] = []
    total_input_tokens = 0
    total_output_tokens = 0
    run_statuses: list[str] = []

    with out_path.open("w", encoding="utf-8") as out:
        for question in questions:
            gold = run_sql(question["gold_sql"])
            if not gold.ok:
                raise RuntimeError(
                    f"gold SQL failed for {question['id']}: {gold.error}"
                )
            statuses: list[str] = []
            for run_index in range(1, RUNS_PER_QUESTION + 1):
                # An API error is raised here after retries, which stops the run.
                generated = generate_sql(question["question"], context)
                predicted = run_sql(generated.sql)
                status = classify_run(predicted, gold)
                statuses.append(status)
                run_statuses.append(status)
                total_input_tokens += generated.input_tokens
                total_output_tokens += generated.output_tokens
                record = {
                    "question_id": question["id"],
                    "category": question["category"],
                    "condition": condition_name,
                    "split": args.split,
                    "run_index": run_index,
                    "generated_sql": generated.sql,
                    "pred_rows": _json_rows(predicted.rows),
                    "gold_rows": _json_rows(gold.rows),
                    "status": status,
                    "error": predicted.error,
                    "input_tokens": generated.input_tokens,
                    "output_tokens": generated.output_tokens,
                    "latency_ms": generated.latency_ms,
                    "model": generated.model,
                }
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                out.flush()
            question_rows.append(
                {
                    "id": question["id"],
                    "category": question["category"],
                    "statuses": statuses,
                    "majority": majority_correct(statuses),
                }
            )

    _print_summary(out_path, question_rows, run_statuses, total_input_tokens, total_output_tokens)


def _print_summary(
    out_path: Path,
    question_rows: list[dict],
    run_statuses: list[str],
    total_input_tokens: int,
    total_output_tokens: int,
) -> None:
    print(f"wrote {out_path}")
    for row in question_rows:
        joined = ",".join(row["statuses"])
        print(f"{row['id']}  {row['category']}  statuses={joined}  majority={row['majority']}")

    question_hits = sum(row["majority"] for row in question_rows)
    run_hits = sum(status == "correct" for status in run_statuses)
    valid_runs = sum(status != "invalid" for status in run_statuses)
    print(f"question_accuracy: {_rate(question_hits, len(question_rows))}")
    print(f"run_accuracy: {_rate(run_hits, len(run_statuses))}")
    print(f"validity_rate: {_rate(valid_runs, len(run_statuses))}")

    categories: dict[str, list[dict]] = {}
    for row in question_rows:
        categories.setdefault(row["category"], []).append(row)
    for category, rows in categories.items():
        hits = sum(item["majority"] for item in rows)
        print(f"category {category}: question_accuracy={_rate(hits, len(rows))}")

    print(f"input_tokens: {total_input_tokens}")
    print(f"output_tokens: {total_output_tokens}")


def _rate(hits: int, total: int) -> str:
    if total == 0:
        return "n/a (0/0)"
    return f"{hits / total:.3f} ({hits}/{total})"


def _json_rows(rows: list[tuple] | None) -> list[list] | None:
    """Turn result rows into JSON lists. Tuples and Decimals are not JSON."""
    if rows is None:
        return None
    return [[_json_value(value) for value in row] for row in rows]


def _json_value(value: object) -> object:
    if isinstance(value, bool) or value is None or isinstance(value, (int, float, str)):
        return value
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


if __name__ == "__main__":
    main()
