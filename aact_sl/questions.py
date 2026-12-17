"""Load and check a question file: a YAML list of questions with gold SQL."""

from pathlib import Path

import yaml

REQUIRED_FIELDS = ("id", "question", "category", "gold_sql")
CATEGORIES = frozenset({"single_table", "multi_table", "aggregation", "ambiguous"})


class QuestionFileError(ValueError):
    """The question file is missing, is not valid YAML, or has a bad entry."""


def load_questions(path: str | Path) -> list[dict]:
    """Return the questions in file order, after checking every entry.

    Each entry must be a mapping whose id, question, category and gold_sql
    are non-empty strings. category must be one of CATEGORIES and ids must
    be unique. Other fields, such as notes, are kept as they are.

    A problem is raised as QuestionFileError naming the file and the entry,
    so a bad file stops a run before any API call is made.
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise QuestionFileError(f"question file not found: {path}") from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise QuestionFileError(f"{path}: not valid YAML ({exc})") from None

    if not isinstance(data, list) or not data:
        raise QuestionFileError(f"{path}: expected a non-empty list of questions")

    seen_ids: set[str] = set()
    for position, entry in enumerate(data, start=1):
        _check_entry(path, position, entry, seen_ids)
    return data


def _check_entry(path: Path, position: int, entry: object, seen_ids: set[str]) -> None:
    where = f"{path}: entry {position}"
    if not isinstance(entry, dict):
        raise QuestionFileError(f"{where} is not a mapping")
    label = f"{where} ({entry.get('id', 'no id')})"
    for field in REQUIRED_FIELDS:
        value = entry.get(field)
        if not isinstance(value, str) or not value.strip():
            raise QuestionFileError(f"{label}: field '{field}' is missing or empty")
    if entry["category"] not in CATEGORIES:
        allowed = ", ".join(sorted(CATEGORIES))
        raise QuestionFileError(
            f"{label}: unknown category '{entry['category']}' (allowed: {allowed})"
        )
    if entry["id"] in seen_ids:
        raise QuestionFileError(f"{label}: duplicate id")
    seen_ids.add(entry["id"])
