"""Summarize run logs and compare two conditions on the same questions.

The input is the JSONL logs that scripts/run_baseline.py writes, one line
per generated query. Nothing here calls the API or the database, so every
number can be recomputed from the logs alone.
"""

import json
import re
import statistics
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from aact_sl.evaluate import majority_correct

REQUIRED_KEYS = ("question_id", "category", "run_index", "generated_sql", "status")

# USD per million tokens (input, output): list prices when the runs were made.
# A model missing here makes the cost "n/a" rather than a wrong number.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-5": (2.00, 10.00),
}

# baseline_20261208T195855.jsonl (dev) or semantic_test_20261216T143052.jsonl (test)
_LOG_NAME = re.compile(r"^(?P<prefix>[a-z]+)(?:_(?P<split>test))?_(?P<stamp>\d{8}T\d{6})\.jsonl$")
_STATUS_MARK = {"correct": "✓", "wrong": "✗", "invalid": "!"}


class RunLogError(ValueError):
    """A run log is empty, is not JSON Lines, or lacks a required field."""


def load_runs(path: str | Path) -> list[dict]:
    """Read one run log. Every line must be a JSON object with REQUIRED_KEYS."""
    path = Path(path)
    records: list[dict] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise RunLogError(f"{path}:{line_no}: not valid JSON ({exc.msg})") from None
        if not isinstance(record, dict):
            raise RunLogError(f"{path}:{line_no}: expected a JSON object")
        missing = [key for key in REQUIRED_KEYS if key not in record]
        if missing:
            raise RunLogError(f"{path}:{line_no}: missing {', '.join(missing)}")
        records.append(record)
    if not records:
        raise RunLogError(f"{path}: no runs")
    return records


def latest_run_file(runs_dir: str | Path, file_prefix: str, split: str) -> Path:
    """Return the newest log for one condition prefix and split.

    Dev logs are named <prefix>_<stamp>.jsonl and test logs
    <prefix>_test_<stamp>.jsonl, where stamp is YYYYMMDDTHHMMSS.
    """
    candidates: list[tuple[str, Path]] = []
    for path in Path(runs_dir).glob("*.jsonl"):
        match = _LOG_NAME.match(path.name)
        if match and match["prefix"] == file_prefix and (match["split"] or "dev") == split:
            candidates.append((match["stamp"], path))
    if not candidates:
        raise FileNotFoundError(f"no '{file_prefix}' log for split '{split}' in {runs_dir}")
    return max(candidates)[1]


def normalize_sql(sql: str) -> str:
    """Lenient form for exact match: case, whitespace and a final ';' ignored."""
    text = sql.strip().rstrip(";").strip().lower()
    return re.sub(r"\s+", " ", text)


def statuses_by_question(records: Iterable[dict]) -> dict[str, list[str]]:
    """Map question id to its run statuses in run order, questions in log order."""
    grouped: dict[str, list[tuple[int, str]]] = {}
    for record in records:
        grouped.setdefault(record["question_id"], []).append((record["run_index"], record["status"]))
    return {qid: [status for _, status in sorted(runs)] for qid, runs in grouped.items()}


def run_cost_usd(record: dict) -> float | None:
    """Cost of one run from its token counts, or None for an unpriced model."""
    prices = PRICES_PER_MTOK.get(record.get("model", ""))
    if prices is None or record.get("input_tokens") is None:
        return None
    input_price, output_price = prices
    return (record["input_tokens"] * input_price + record.get("output_tokens", 0) * output_price) / 1e6


@dataclass(frozen=True)
class ConditionSummary:
    """Scores and costs of one condition on one split.

    A question counts as correct when most of its runs are correct
    (evaluate.majority_correct). exact_match_runs is None without gold SQL.
    """

    condition: str
    models: tuple[str, ...]
    questions: int
    runs: int
    question_hits: int
    run_hits: int
    valid_runs: int
    exact_match_runs: int | None
    by_category: dict[str, tuple[int, int]]
    mean_input_tokens: float | None
    mean_output_tokens: float | None
    median_latency_ms: float | None
    p90_latency_ms: float | None
    total_cost_usd: float | None

    @property
    def question_accuracy(self) -> float:
        return self.question_hits / self.questions

    @property
    def run_accuracy(self) -> float:
        return self.run_hits / self.runs

    @property
    def cost_per_correct_run_usd(self) -> float | None:
        if self.total_cost_usd is None or self.run_hits == 0:
            return None
        return self.total_cost_usd / self.run_hits


def summarize(records: list[dict], gold_sql_by_id: dict[str, str] | None = None) -> ConditionSummary:
    """Score one log: accuracy per question and per run, validity, tokens, latency, cost."""
    by_question = statuses_by_question(records)
    category_of = {record["question_id"]: record["category"] for record in records}
    hits = {qid: majority_correct(statuses) for qid, statuses in by_question.items()}

    by_category: dict[str, tuple[int, int]] = {}
    for qid, hit in hits.items():
        done, total = by_category.get(category_of[qid], (0, 0))
        by_category[category_of[qid]] = (done + hit, total + 1)

    exact = None
    if gold_sql_by_id is not None:
        exact = sum(
            normalize_sql(record["generated_sql"]) == normalize_sql(gold_sql_by_id[record["question_id"]])
            for record in records
        )

    costs = [run_cost_usd(record) for record in records]
    return ConditionSummary(
        condition=str(records[0].get("condition", "unknown")),
        models=tuple(sorted({str(record.get("model", "unknown")) for record in records})),
        questions=len(by_question),
        runs=len(records),
        question_hits=sum(hits.values()),
        run_hits=sum(record["status"] == "correct" for record in records),
        valid_runs=sum(record["status"] != "invalid" for record in records),
        exact_match_runs=exact,
        by_category=dict(sorted(by_category.items())),
        mean_input_tokens=_mean(record.get("input_tokens") for record in records),
        mean_output_tokens=_mean(record.get("output_tokens") for record in records),
        median_latency_ms=_percentile((record.get("latency_ms") for record in records), 50),
        p90_latency_ms=_percentile((record.get("latency_ms") for record in records), 90),
        total_cost_usd=None if any(cost is None for cost in costs) else sum(costs),
    )


def compare_markdown(
    baseline: list[dict],
    proposed: list[dict],
    gold_sql_by_id: dict[str, str] | None = None,
    labels: tuple[str, str] = ("A (raw schema)", "B (semantic layer)"),
) -> str:
    """Markdown tables comparing two logs that cover the same questions."""
    base_q = statuses_by_question(baseline)
    prop_q = statuses_by_question(proposed)
    if set(base_q) != set(prop_q):
        only = sorted(set(base_q) ^ set(prop_q))
        raise ValueError(f"the two logs cover different questions: {', '.join(only)}")

    a = summarize(baseline, gold_sql_by_id)
    b = summarize(proposed, gold_sql_by_id)
    la, lb = labels
    lines = [
        "## Overall",
        "",
        f"| Metric | {la} | {lb} |",
        "|---|---|---|",
        f"| Model | {', '.join(a.models)} | {', '.join(b.models)} |",
        f"| Question accuracy (majority of runs correct) | {_frac(a.question_hits, a.questions)} | {_frac(b.question_hits, b.questions)} |",
        f"| Run accuracy | {_frac(a.run_hits, a.runs)} | {_frac(b.run_hits, b.runs)} |",
        f"| Valid SQL (executed without error) | {_frac(a.valid_runs, a.runs)} | {_frac(b.valid_runs, b.runs)} |",
    ]
    if a.exact_match_runs is not None and b.exact_match_runs is not None:
        lines.append(
            f"| Exact SQL match (case and whitespace ignored) | {_frac(a.exact_match_runs, a.runs)} | {_frac(b.exact_match_runs, b.runs)} |"
        )
    lines += [
        f"| Mean input tokens per run | {_num(a.mean_input_tokens)} | {_num(b.mean_input_tokens)} |",
        f"| Mean output tokens per run | {_num(a.mean_output_tokens)} | {_num(b.mean_output_tokens)} |",
        f"| Median / p90 model latency (ms) | {_num(a.median_latency_ms)} / {_num(a.p90_latency_ms)} | {_num(b.median_latency_ms)} / {_num(b.p90_latency_ms)} |",
        f"| Estimated cost of all runs (USD) | {_usd(a.total_cost_usd)} | {_usd(b.total_cost_usd)} |",
        f"| Estimated cost per correct run (USD) | {_usd(a.cost_per_correct_run_usd)} | {_usd(b.cost_per_correct_run_usd)} |",
        "",
        "## By category (question accuracy)",
        "",
        f"| Category | Questions | {la} | {lb} |",
        "|---|---|---|---|",
    ]
    for category in sorted(set(a.by_category) | set(b.by_category)):
        a_hits, total = a.by_category.get(category, (0, 0))
        b_hits, _ = b.by_category.get(category, (0, 0))
        lines.append(f"| {category} | {total} | {_frac(a_hits, total)} | {_frac(b_hits, total)} |")

    category_of = {record["question_id"]: record["category"] for record in baseline}
    lines += [
        "",
        "## Per question",
        "",
        "✓ correct, ✗ wrong result, ! SQL error. A question is correct when most runs are.",
        "",
        f"| Question | Category | {la} | {lb} |",
        "|---|---|---|---|",
    ]
    for qid in base_q:
        lines.append(f"| {qid} | {category_of[qid]} | {_marks(base_q[qid])} | {_marks(prop_q[qid])} |")
    return "\n".join(lines) + "\n"


def _marks(statuses: list[str]) -> str:
    return "".join(_STATUS_MARK.get(status, "?") for status in statuses)


def _frac(hits: int, total: int) -> str:
    if total == 0:
        return "n/a"
    return f"{hits}/{total} ({100 * hits / total:.1f}%)"


def _num(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.0f}"


def _usd(value: float | None) -> str:
    return "n/a" if value is None else f"${value:.4f}"


def _mean(values: Iterable[float | None]) -> float | None:
    present = [value for value in values if value is not None]
    return statistics.mean(present) if present else None


def _percentile(values: Iterable[float | None], pct: int) -> float | None:
    present = sorted(value for value in values if value is not None)
    if not present:
        return None
    if len(present) == 1:
        return present[0]
    # quantiles(n=100) returns the 1st..99th percentile cut points.
    return statistics.quantiles(present, n=100, method="inclusive")[pct - 1]
