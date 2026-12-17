"""Tests for loading and checking question files. No database or API."""

from pathlib import Path

import pytest
import yaml

from aact_sl.questions import CATEGORIES, REQUIRED_FIELDS, QuestionFileError, load_questions

ROOT = Path(__file__).resolve().parents[1]

GOOD_ENTRY = {
    "id": "q1",
    "question": "How many studies?",
    "category": "single_table",
    "gold_sql": "SELECT COUNT(*) FROM ctgov.studies",
}


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "questions.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _entry_yaml(*entries: dict) -> str:
    return yaml.safe_dump(list(entries), sort_keys=False)


def test_loads_valid_file_and_keeps_extra_fields(tmp_path: Path) -> None:
    path = _write(tmp_path, _entry_yaml({**GOOD_ENTRY, "notes": "kept as is"}))
    questions = load_questions(path)
    assert questions == [{**GOOD_ENTRY, "notes": "kept as is"}]


def test_accepts_a_string_path(tmp_path: Path) -> None:
    path = _write(tmp_path, _entry_yaml(GOOD_ENTRY))
    assert load_questions(str(path))[0]["id"] == "q1"


@pytest.mark.parametrize(("name", "count", "prefix"), [("dev", 10, "q"), ("test", 40, "t")])
def test_project_question_files_are_valid(name: str, count: int, prefix: str) -> None:
    questions = load_questions(ROOT / "questions" / f"{name}_questions.yaml")
    assert len(questions) == count
    assert all(q["id"].startswith(prefix) for q in questions)
    assert {q["category"] for q in questions} <= CATEGORIES


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(QuestionFileError, match="not found"):
        load_questions(tmp_path / "nope.yaml")


def test_invalid_yaml_raises(tmp_path: Path) -> None:
    with pytest.raises(QuestionFileError, match="not valid YAML"):
        load_questions(_write(tmp_path, "- id: [unclosed\n"))


@pytest.mark.parametrize("text", ["", "id: q1\n", "[]\n"])
def test_top_level_must_be_a_nonempty_list(tmp_path: Path, text: str) -> None:
    with pytest.raises(QuestionFileError, match="non-empty list"):
        load_questions(_write(tmp_path, text))


def test_entry_must_be_a_mapping(tmp_path: Path) -> None:
    with pytest.raises(QuestionFileError, match="entry 1 is not a mapping"):
        load_questions(_write(tmp_path, "- just a string\n"))


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_raises(tmp_path: Path, field: str) -> None:
    entry = {key: value for key, value in GOOD_ENTRY.items() if key != field}
    with pytest.raises(QuestionFileError, match=f"field '{field}' is missing or empty"):
        load_questions(_write(tmp_path, _entry_yaml(entry)))


def test_blank_field_raises(tmp_path: Path) -> None:
    with pytest.raises(QuestionFileError, match="field 'gold_sql' is missing or empty"):
        load_questions(_write(tmp_path, _entry_yaml({**GOOD_ENTRY, "gold_sql": "   "})))


def test_unknown_category_raises(tmp_path: Path) -> None:
    with pytest.raises(QuestionFileError, match="unknown category 'easy'"):
        load_questions(_write(tmp_path, _entry_yaml({**GOOD_ENTRY, "category": "easy"})))


def test_duplicate_id_raises(tmp_path: Path) -> None:
    text = _entry_yaml(GOOD_ENTRY, GOOD_ENTRY)
    with pytest.raises(QuestionFileError, match=r"entry 2 \(q1\): duplicate id"):
        load_questions(_write(tmp_path, text))
