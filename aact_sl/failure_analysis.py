"""Explain failed runs by the agreed definitions that the generated SQL leaves out.

This is a heuristic, not a proof. Each definition in semantic_layer/layer.yaml
has a literal that its SQL form always contains, for example
start_date_type = 'ACTUAL'. A question "needs" a definition when that literal
is in its gold SQL. A run "missed" the definition when the question needs it
and the generated SQL does not contain it.

Column names are matched without regard to case. Values are matched exactly,
because the database compares them exactly: 'Interventional' is not
'INTERVENTIONAL'. The check can over-report (a query can reach the same rows
another way, such as phase LIKE '%PHASE2%') and under-report (a literal can
be present but used wrongly), so its counts describe likely causes.
"""

import re
from collections import Counter
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DefinitionCheck:
    name: str
    label: str
    pattern: re.Pattern[str]


def _value_check(column: str, value: str) -> re.Pattern[str]:
    """column = 'value', column <> 'value', or column IN (..., 'value', ...)."""
    return re.compile(
        rf"(?i:\b{column}\b)\s*(?:(?:=|<>|!=)\s*|(?i:in)\s*\([^)]*?)'{re.escape(value)}'"
    )


DEFINITION_CHECKS: tuple[DefinitionCheck, ...] = (
    DefinitionCheck("trial", "trial: study_type = 'INTERVENTIONAL'",
                    _value_check("study_type", "INTERVENTIONAL")),
    DefinitionCheck("observational", "observational: study_type = 'OBSERVATIONAL'",
                    _value_check("study_type", "OBSERVATIONAL")),
    DefinitionCheck("started", "started: start_date_type = 'ACTUAL'",
                    _value_check("start_date_type", "ACTUAL")),
    DefinitionCheck("phase_2_mixed", "Phase 2 includes 'PHASE1/PHASE2'",
                    re.compile(r"'PHASE1/PHASE2'")),
    DefinitionCheck("phase_3_mixed", "Phase 3 includes 'PHASE2/PHASE3'",
                    re.compile(r"'PHASE2/PHASE3'")),
    DefinitionCheck("alzheimers_mesh", "Alzheimer's via MeSH term 'alzheimer disease'",
                    re.compile(r"(?i:mesh_term\s*(?:=|like|ilike)\s*'%?alzheimer disease%?')")),
    DefinitionCheck("alzheimers_free_text", "Alzheimer's via free-text condition names",
                    re.compile(r"(?i:(?:downcase_name|\bname\b\)?)\s*(?:like|ilike)\s*'%alzheimer%')")),
    DefinitionCheck("lead_sponsor", "lead sponsor: lead_or_collaborator = 'lead'",
                    _value_check("lead_or_collaborator", "lead")),
    DefinitionCheck("us_site", "US site: country = 'United States'",
                    _value_check("country", "United States")),
    DefinitionCheck("recruiting", "recruiting: overall_status = 'RECRUITING'",
                    _value_check("overall_status", "RECRUITING")),
    DefinitionCheck("terminated", "terminated: overall_status = 'TERMINATED'",
                    _value_check("overall_status", "TERMINATED")),
)
_LABELS = {check.name: check.label for check in DEFINITION_CHECKS}
_SAME_ROWS = ("the query reached the same rows another way, such as ILIKE, "
              "or the filter did not change the answer for that question")


def required_definitions(gold_sql: str) -> list[str]:
    """Names of the definitions whose literal appears in the gold SQL."""
    return [check.name for check in DEFINITION_CHECKS if check.pattern.search(gold_sql)]


def missed_definitions(generated_sql: str, gold_sql: str) -> list[str]:
    """Definitions the gold SQL uses but the generated SQL does not contain."""
    return [
        check.name
        for check in DEFINITION_CHECKS
        if check.pattern.search(gold_sql) and not check.pattern.search(generated_sql or "")
    ]


@dataclass
class FailureBreakdown:
    """Counts over one run log. A failed run is one that is wrong or invalid."""

    runs: int = 0
    failed: int = 0
    invalid: int = 0
    failed_with_miss: int = 0
    shape_mismatch: int = 0
    correct_with_miss: int = 0
    needed: Counter = field(default_factory=Counter)
    missed: Counter = field(default_factory=Counter)
    only_miss: Counter = field(default_factory=Counter)
    invalid_errors: Counter = field(default_factory=Counter)
    unexplained: list[tuple[str, int]] = field(default_factory=list)
    examples: list[dict] = field(default_factory=list)


def analyze(records: list[dict], questions_by_id: dict[str, dict], max_examples: int = 3) -> FailureBreakdown:
    """Count, over all runs, which needed definitions were missed and how runs failed.

    questions_by_id maps a question id to its entry in the question file
    (question text and gold_sql). One example is kept for each of the most
    often missed definitions, at most max_examples, each from a different
    question.
    """
    result = FailureBreakdown(runs=len(records))
    failed_runs: list[tuple[dict, list[str]]] = []
    for record in records:
        gold_sql = questions_by_id[record["question_id"]]["gold_sql"]
        result.needed.update(required_definitions(gold_sql))
        missed = missed_definitions(record["generated_sql"], gold_sql)
        if record["status"] == "correct":
            result.correct_with_miss += bool(missed)
            continue
        result.failed += 1
        failed_runs.append((record, missed))
        result.missed.update(missed)
        if len(missed) == 1:
            result.only_miss[missed[0]] += 1
        if record["status"] == "invalid":
            result.invalid += 1
            result.invalid_errors[_first_line(record.get("error"))] += 1
        shape_differs = record["status"] == "wrong" and _width(record.get("pred_rows")) != _width(record.get("gold_rows"))
        result.shape_mismatch += shape_differs
        if missed:
            result.failed_with_miss += 1
        elif not shape_differs and record["status"] == "wrong":
            result.unexplained.append((record["question_id"], record["run_index"]))

    used_questions: set[str] = set()
    for name, _ in result.missed.most_common():
        if len(result.examples) >= max_examples:
            break
        for record, missed in failed_runs:
            if name in missed and record["question_id"] not in used_questions:
                question = questions_by_id[record["question_id"]]
                result.examples.append({
                    "question_id": record["question_id"],
                    "question": question["question"],
                    "missed": missed,
                    "generated_sql": record["generated_sql"],
                })
                used_questions.add(record["question_id"])
                break
    return result


def breakdown_markdown(b: FailureBreakdown, heading: str) -> str:
    """Markdown section: the failure counts, a definition table and examples."""
    lines = [f"## {heading}", ""]
    if b.failed == 0:
        lines += [f"No failed runs out of {b.runs}.", ""]
        if b.correct_with_miss:
            lines += [f"{b.correct_with_miss} correct runs lack a literal the gold SQL uses: {_SAME_ROWS}.", ""]
        return "\n".join(lines)

    lines += [
        f"- Failed runs: {b.failed} of {b.runs} ({b.failed - b.invalid} wrong result, {b.invalid} SQL error).",
        f"- Failed runs missing at least one needed definition: {b.failed_with_miss} of {b.failed}.",
        f"- Wrong runs that also returned a different number of columns: {b.shape_mismatch}.",
        f"- Wrong runs with no missed definition and the right columns: {len(b.unexplained)}"
        + (f" ({', '.join(f'{q} run {i}' for q, i in b.unexplained)})" if b.unexplained else "") + ".",
        f"- Correct runs that lack a needed literal ({_SAME_ROWS}): {b.correct_with_miss}.",
        "",
        "| Definition | Runs whose question needs it | Failed runs missing it | Failed runs where it is the only miss |",
        "|---|---|---|---|",
    ]
    for check in DEFINITION_CHECKS:
        if b.needed[check.name]:
            lines.append(f"| {check.label} | {b.needed[check.name]} | {b.missed[check.name]} | {b.only_miss[check.name]} |")
    if b.invalid_errors:
        lines += ["", "SQL errors:", ""]
        lines += [f"- {count} × {message}" for message, count in b.invalid_errors.most_common()]
    if b.examples:
        lines += ["", "### Examples", ""]
        for example in b.examples:
            missed = "; ".join(_LABELS[name] for name in example["missed"])
            lines += [
                f"**{example['question_id']}**: {example['question']}",
                "",
                f"Missed: {missed}",
                "",
                "```sql",
                example["generated_sql"].strip(),
                "```",
                "",
            ]
    return "\n".join(lines).rstrip() + "\n"


def _width(rows: list | None) -> int | None:
    return len(rows[0]) if rows else None


def _first_line(message: str | None) -> str:
    return (message or "unknown error").strip().splitlines()[0][:120]
