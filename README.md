# AACT semantic layer

Does a semantic layer make an LLM write correct SQL over a real, messy database?
This project tests that on **AACT**, the PostgreSQL copy of ClinicalTrials.gov
(609,804 registered studies), with 50 hand-written questions and an automatic,
execution-based evaluation.

- **Input:** a question in plain English, e.g. *"How many Phase 3 Alzheimer's
  disease trials started in 2024?"*
- **Output:** one PostgreSQL `SELECT` statement, run read-only, and its rows.

The same model and the same prompt are used in two conditions. Only the context
changes:

| Condition | Context the model sees |
|---|---|
| **A: raw schema** (baseline) | The 6 core tables as `CREATE TABLE` text: column names, types, foreign keys. |
| **B: semantic layer** | The same schema plus [`semantic_layer/layer.yaml`](semantic_layer/layer.yaml): 5 general rules and 13 business definitions, e.g. what counts as a *trial*, when a study *started*, how mixed phases are counted, which studies are about *Alzheimer's disease*. |

Why it matters: questions like "how many Phase 3 trials" have several plausible
SQL answers on AACT (estimated vs actual start dates, `PHASE2/PHASE3` trials,
MeSH terms vs free-text condition names). An analyst, or an LLM, that picks a
different reading gets a confident, plausible, wrong number. A semantic layer
writes the agreed reading down once, under version control.

## Results

Test split: 40 held-out questions, 3 runs each, `claude-sonnet-5-5`. The test
set was frozen before the layer was designed (commit `48c9a6d`) and run once,
after `layer.yaml` was final.

| Metric | A: raw schema | B: semantic layer |
|---|---|---|
| Question accuracy (majority of 3 runs correct) | **3/40 (7.5%)** | **40/40 (100%)** |
| Run accuracy | 11/120 (9.2%) | 120/120 (100%) |
| Valid SQL (executed without error) | 117/120 | 120/120 |
| Aggregation questions | 0/24 | 24/24 |
| Mean input tokens per run | 1,750 | 3,140 (1.79×) |
| Median model latency | 4.9 s | 3.6 s |
| Estimated cost, all 120 runs | $1.02 | $1.32 |
| Estimated cost per correct run | $0.093 | $0.011 |

Dev split (10 questions): A 2/10, B 10/10.

Full tables, every question's runs and the failure analysis:
[`docs/results_test.md`](docs/results_test.md) and
[`docs/results_dev.md`](docs/results_dev.md). Both are generated from the run
logs by `python -m scripts.compare_runs`.

**Why A fails.** All 109 of A's failed test runs leave out at least one agreed
definition that the gold SQL uses (`aact_sl/failure_analysis.py`). The most
common are no `start_date_type = 'ACTUAL'` filter (98 runs), no
`study_type = 'INTERVENTIONAL'` filter when the question says "trials" (93),
and Phase 3 or Phase 2 without the mixed-phase values (46 and 36). Some runs
used values in the wrong case, such as `overall_status = 'Terminated'`, which
match nothing. 3 runs timed out at the 30-second statement limit.

**Trade-off.** B sends 1.79× the input tokens, so all its runs cost about 30%
more in total. Because it is right far more often, the cost per correct answer
is about 8× lower, and its responses were not slower.

### Limitations

- **The layer encodes the definitions the gold answers use.** The questions and
  the layer follow the same agreed definitions, and every definition in the
  layer also appears in the dev questions. B's 100% shows that the model
  applies the definitions when it is given them. It does not show that the
  layer helps with questions that need definitions it does not contain.
- A's errors are mostly about conventions it was never told, not SQL skill.
  A fairer baseline could include the definitions as plain prose.
- 50 questions, written by the two team members, over one database snapshot,
  with one model and 3 runs per question. B is at the ceiling, so this test set
  cannot separate better layers from each other.
- Execution match can accept a query that is right for the wrong reason.
  Exact SQL match was 0% for both conditions, so it says nothing here.
- The Alzheimer's definition (MeSH term or free-text name) also catches a few
  amyloidosis trials (for example NCT06563895, NCT03860935, NCT04270175).

### Responsible use

A wrong count over clinical-trial data looks as convincing as a right one, and
could be repeated in a report or a funding decision. Mitigations in this
project: every answer is shown with the SQL that produced it, the definitions
behind it are in one reviewed file, the database connection is read-only with
a timeout and a row limit, and accuracy is measured on held-out questions
before the numbers are trusted. AACT is public registry data with no
patient-level records.

## How it works

```mermaid
flowchart LR
    Q["questions/*.yaml<br/>question + gold SQL"] --> RUN["scripts/run_baseline.py<br/>scripts/ask.py"]
    A["schema.py<br/>Condition A: raw schema"] --> CTX["conditions.py"]
    B["semantic_layer/layer.yaml<br/>Condition B: rules + definitions"] --> CTX
    CTX --> RUN
    RUN --> P["prompts.py + llm.py<br/>Claude returns one SELECT"]
    P --> X["executor.py<br/>read-only PostgreSQL"]
    X --> E["evaluate.py<br/>execution match vs gold"]
    E --> LOG["runs/*.jsonl"]
    LOG --> REP["report.py + failure_analysis.py"]
    REP --> DOC["docs/results_*.md"]
```

1. **Context.** `conditions.py` maps A to `raw_schema_text()` (built from the
   PostgreSQL catalog) and B to `semantic_layer_text()` (the YAML file).
2. **Generation.** `prompts.py` holds the one system prompt both conditions
   share. `llm.py` calls Claude, retries rate limits and connection errors,
   and pulls the SQL out of the reply.
3. **Execution.** `executor.py` runs one statement in a read-only transaction
   that is always rolled back, with a 30-second timeout and a 10,000-row cap.
   A database error comes back as a value, so a bad query is scored, not
   crashed on.
4. **Scoring.** `evaluate.py` compares result values with the gold SQL's
   result: same number of columns, column and row order ignored, numbers
   compared by value. A run is correct, wrong, or invalid (SQL error). A
   question is correct when most of its 3 runs are.
5. **Reporting.** `report.py` turns run logs into accuracy, validity, token,
   latency and cost tables. `failure_analysis.py` checks each failed run for
   definitions the gold SQL uses but the generated SQL left out.

## Repository layout

```
aact_sl/                    Python package
  __init__.py               package marker and module overview
  questions.py              load and check a question file
  schema.py                 Condition A context, from the database catalog
  semantic_layer.py         Condition B context, from semantic_layer/layer.yaml
  conditions.py             the two conditions
  prompts.py                the shared system prompt and user message
  llm.py                    Claude call that returns one SQL statement
  executor.py               run one statement read-only
  evaluate.py               execution match and run labels
  pipeline.py               answer one new question end to end
  report.py                 summaries and A-vs-B comparison from run logs
  failure_analysis.py       which definitions failed runs left out
semantic_layer/layer.yaml   the semantic layer (Condition B)
questions/                  dev_questions.yaml (q01-q10), test_questions.yaml (t01-t40)
scripts/
  run_baseline.py           run one condition on one split (calls the API)
  ask.py                    ask one new question (calls the API once)
  compare_runs.py           A-vs-B report from run logs (no API)
  check_gold.py             run every gold query, read-only (no API)
  show_schema.py            print the Condition A context
  try_llm.py                one-off check: generate SQL for q01
runs/                       JSONL logs, one line per generated query
docs/                       results_test.md, results_dev.md (generated); baseline_dev_run.md (first run, Nov 18)
tests/                      pytest unit tests
```

## Setup

Requirements: Python 3.11+, PostgreSQL 14+, about 25 GB of free disk.

1. **Get the data.** The project uses the AACT PostgreSQL snapshot of
   2026-11-03 (`20261103_clinical_trials_ctgov.zip`, 2.4 GB, containing
   `postgres.dmp`). AACT only offers snapshots from the last month on its
   [snapshots page](https://aact.ctti-clinicaltrials.org/snapshots), so a team
   member shares this file. Check it before restoring:

   ```bash
   shasum -a 256 20261103_clinical_trials_ctgov.zip
   # ea8209a28d38be228d01dfd0587fc841c5315ffdee6707de4b586ba83746ffff
   ```

2. **Restore it.** The dump stays on your machine (`*.dmp` is gitignored).

   ```bash
   unzip 20261103_clinical_trials_ctgov.zip postgres.dmp
   createdb aact
   pg_restore --no-owner --no-privileges -d aact postgres.dmp
   ```

   The code connects with `dbname=aact`; set `AACT_DSN` to use another
   connection string.

3. **Install.**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

4. **API key**, only for commands that call the model (`run_baseline`, `ask`,
   `try_llm`). Keep it in your shell, never in a file in the repository.

   ```bash
   export ANTHROPIC_API_KEY="your-key"
   ```

5. **Check the restore.** `q06` should print `4114`.

   ```bash
   python3 -m scripts.check_gold --split dev
   ```

## Usage

Run from the project root.

```bash
# Unit tests. The executor and schema tests need the database; none call the API.
python3 -m pytest -v

# Ask a new question (one API call). Condition B by default.
python3 -m scripts.ask "How many Phase 3 Alzheimer's disease trials started in 2024?"
python3 -m scripts.ask "How many observational studies are there?" --condition A

# Score a condition on the dev split: 3 API calls per question, log written to runs/.
python3 -m scripts.run_baseline --condition B --split dev

# Rebuild the comparison reports from the logs (no API, no database).
python3 -m scripts.compare_runs --split test --out docs/results_test.md
python3 -m scripts.compare_runs --split dev --out docs/results_dev.md
```

`run_baseline --split test` exists to reproduce the final run. The test split
is held out: develop against dev, and treat a new test run as a new final
result.

## Team

Xinyuan Wang, Esther Keerthi Suravarapu.

## References

1. Clinical Trials Transformation Initiative. *AACT: Aggregate Analysis of
   ClinicalTrials.gov*, PostgreSQL snapshot of 2026-11-03.
   https://aact.ctti-clinicaltrials.org
2. Yu et al. *Spider: A Large-Scale Human-Labeled Dataset for Complex and
   Cross-Domain Semantic Parsing and Text-to-SQL Task.* EMNLP 2018.
3. Li et al. *Can LLM Already Serve as a Database Interface? A BIg Bench for
   Large-Scale Database Grounded Text-to-SQLs (BIRD).* NeurIPS 2023.
4. Lei et al. *Spider 2.0: Evaluating Language Models on Real-World Enterprise
   Text-to-SQL Workflows.* ICLR 2025.
5. dbt Labs. *dbt Semantic Layer* documentation. https://docs.getdbt.com
6. Libraries: `anthropic` (Anthropic Python SDK), `psycopg` 3, `PyYAML`,
   `pytest`; versions pinned in `requirements.txt`. PostgreSQL.
