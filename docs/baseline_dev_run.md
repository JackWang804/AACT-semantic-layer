# Baseline Run: Scoring and Error Analysis

> Historical note: this is the first Condition A run, made on 2026-11-18 when the dev set had
> 5 questions. The final results are in [results_test.md](results_test.md) and
> [results_dev.md](results_dev.md).

Run log: `runs/baseline_20261118T150301.jsonl`
Condition A (raw schema), 5 development questions, 3 runs per question. See the README for how the pipeline works.

## 1. How Outputs Are Scored

For every question, the gold SQL and the generated SQL are both executed on the same database snapshot, and their **result values** are compared. Column names and row order are ignored, and numeric types are normalized (for example, an integer and a decimal with the same value are treated as equal).

Each run receives one of three labels:

| Label | Meaning |
|---|---|
| `correct` | The generated SQL ran, and its result matches the gold result |
| `wrong` | The generated SQL ran, but its result differs from the gold result (or was truncated) |
| `invalid` | The generated SQL failed to execute |

A question counts as correct if at least 2 of its 3 runs are `correct`. Reported metrics:

- **Question-level accuracy**: share of questions answered correctly by majority vote.
- **Run-level accuracy**: share of all runs labeled `correct`.
- **Validity rate**: share of all runs whose SQL executed without error.
- **Accuracy per category**.

## 2. Results

| ID | Question | Category | Runs | Majority | Predicted | Gold |
|---|---|---|---|---|---|---|
| q01 | How many studies started in 2024? | ambiguous | wrong, wrong, wrong | ✗ | 40,782 | 33,376 |
| q02 | How many trials started in 2025? | ambiguous | wrong, wrong, wrong | ✗ | 40,407 | 24,226 |
| q03 | How many studies have been terminated? | single_table | correct, correct, correct | ✓ | 34,641 | 34,641 |
| q04 | How many Phase 3 trials are there? | ambiguous | wrong, wrong, wrong | ✗ | 42,498 | 50,142 |
| q05 | How many Phase 2 trials are there? | ambiguous | wrong, wrong, wrong | ✗ | 66,006 | 83,184 |

| Metric | Value |
|---|---|
| Question-level accuracy | 1/5 (20%) |
| Run-level accuracy | 3/15 (20%) |
| Validity rate | 15/15 (100%) |
| Accuracy, ambiguous | 0/4 |
| Accuracy, single_table | 1/1 |

Every generated query executed, yet none of the four ambiguous questions was answered correctly.

## 3. Where the Baseline Went Wrong

### q01: missed the actual/estimated distinction

All three runs produced the same query, filtering only on the date range:

```sql
SELECT COUNT(*) AS study_count
FROM ctgov.studies
WHERE start_date >= DATE '2024-01-01'
  AND start_date < DATE '2025-01-01';
```

The result, 40,782, is exactly 33,376 studies with an ACTUAL start date plus 7,406 with an ESTIMATED one. The gold definition counts only actual starts. The column `start_date_type` was in the schema the model saw, but the model never used it.

### q02: missed both qualifiers

All three runs again filtered only on the date range. The result decomposes exactly by study type and start date type:

| Study type | Start date type | Count | In gold? |
|---|---|---|---|
| INTERVENTIONAL | ACTUAL | 24,226 | Yes (gold answer) |
| INTERVENTIONAL | ESTIMATED | 6,874 | No: start not confirmed |
| OBSERVATIONAL | ACTUAL | 6,814 | No: not a trial |
| OBSERVATIONAL | ESTIMATED | 2,493 | No: neither |
| **Total returned** | | **40,407** | |

Missing only the ACTUAL filter would have given 31,100; missing only the INTERVENTIONAL filter, 31,040. The value 40,407 shows the model missed both. It aliased the result `trials_started_2025` while counting all studies, so it believed it was counting trials.

### q03: correct (control question)

All three runs used `WHERE overall_status = 'TERMINATED'`. The control confirms that loading, execution, and scoring work, so the failures elsewhere come from the model. The model wrote the value in the correct upper case without seeing sample values, which suggests prior knowledge of AACT value conventions.

### q04: excluded Phase 2/3 trials

The three runs used three different queries, all returning 42,498 (`PHASE3` only):

- `WHERE phase IN ('PHASE3', 'Phase 3')`
- `COUNT(DISTINCT nct_id)` with the same `IN` list
- `WHERE UPPER(REPLACE(phase, ' ', '')) = 'PHASE3'`

The model was unsure of the value format and hedged against it, so the format was not the problem. The gold answer also counts the 7,644 `PHASE2/PHASE3` trials, following the rule in the annual Alzheimer's drug development pipeline review: a trial spanning two phases is assigned the higher phase (Cummings et al., 2025). The three different queries with identical results also show why scoring compares results rather than SQL text.

### q05: excluded Phase 1/2 trials

The runs used `phase = 'PHASE2'` or `IN ('PHASE2', 'Phase 2')`, returning 66,006. Under the same higher-phase rule, the gold answer also counts the 17,178 `PHASE1/PHASE2` trials.

## 4. Error Types

There were no syntax errors, no wrong joins, and no hallucinated columns. All four errors are filter errors, and they fall into two kinds:

| Error type | Questions | Description |
|---|---|---|
| Missing qualifier | q01, q02 | The needed column is in the raw schema, and the wording of the question points to it, but the model did not apply it |
| Convention mismatch | q04, q05 | The gold answer follows a domain convention that cannot be inferred from the schema |

These two kinds should be reported separately. A missing qualifier is a genuine miss by the baseline; a convention mismatch measures whether a semantic layer can supply knowledge the raw schema lacks.

The errors were also systematic: every question had the same label in all three runs, and q01 to q03 produced identical SQL across runs.

## Reference

Cummings, J. L., Zhou, Y., Lee, G., & Zhong, K. (2025). Alzheimer's disease drug development pipeline: 2025. *Alzheimer's & Dementia: Translational Research & Clinical Interventions*. https://doi.org/10.1002/trc2.70098
