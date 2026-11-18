# AACT semantic layer

This project tests whether a semantic layer improves LLM text-to-SQL accuracy
on the AACT clinical-trials database (PostgreSQL, schema `ctgov`).

Condition A, the raw-schema baseline, is implemented. The model sees only the
tables, columns, types, and in-scope foreign keys that the database declares.
Condition B, the semantic layer, is not built yet. There are no Condition B
results.

## Repository layout

- `aact_sl/` — Python package.
- `aact_sl/__init__.py` — package marker.
- `aact_sl/questions.py` — loads a question YAML file.
- `aact_sl/executor.py` — runs one read-only SQL statement and returns rows or a database error.
- `aact_sl/schema.py` — builds the Condition A raw-schema text from the catalog.
- `aact_sl/prompts.py` — the system prompt shared by both conditions, plus the user message.
- `aact_sl/llm.py` — asks Claude for one PostgreSQL SELECT statement.
- `aact_sl/evaluate.py` — compares result values and labels a run correct, wrong, or invalid.
- `questions/dev_questions.yaml` — five development questions with gold SQL.
- `tests/` — pytest tests. The LLM tests do not call the API.
- `scripts/check_gold.py` — runs every gold SQL statement and prints the result.
- `scripts/show_schema.py` — prints the raw schema text and its length.
- `scripts/try_llm.py` — generates SQL for question q01 once and runs it next to the gold SQL.
- `scripts/run_baseline.py` — Condition A: three generations per dev question, scored and written to `runs/`.
- `docs/baseline_dev_run.md` — write-up of the first Condition A run.
- `runs/` — JSONL logs from baseline runs. The database dump is not in this repository.

## Setup

Requirements: Python 3.11 or newer, and PostgreSQL 14 or newer.

1. Download the AACT PostgreSQL dump dated 2026-11-03 from the
   [AACT snapshots page](https://aact.ctti-clinicaltrials.org/snapshots).
2. Create the database and restore the dump. The dump stays on your machine;
   `*.dmp` is gitignored.

```bash
createdb aact
pg_restore --no-owner --no-privileges -d aact postgres.dmp
```

3. Create a virtual environment and install dependencies.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

4. Set the API key in your environment. Do not put it in a file that gets committed.

```bash
export ANTHROPIC_API_KEY="your-key"
```

The SQL runner connects with `dbname=aact` unless `AACT_DSN` is set.

## Usage

Run these from the project root with `python3 -m`:

```bash
python3 -m pytest -v
python3 -m scripts.check_gold
python3 -m scripts.show_schema
python3 -m scripts.run_baseline
```

`run_baseline` calls the Anthropic API (three times per question) and writes
`runs/baseline_<timestamp>.jsonl`.

## Current results

Condition A has been run once on the five dev questions, with three
generations each. Every generated query executed. Question-level majority
accuracy was 1 out of 5: only the single-table question was correct on all
three runs, and the four ambiguous questions were not. The run log is
`runs/baseline_20261118T150301.jsonl`. The write-up is in
[docs/baseline_dev_run.md](docs/baseline_dev_run.md).

## Team

Xinyuan Wang, Esther Keerthi Suravarapu.
