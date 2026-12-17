"""aact_sl: does a semantic layer improve LLM text-to-SQL on AACT clinical-trials data?

Modules, in pipeline order:

- questions: load and check the dev and test question files.
- schema / semantic_layer: the context text for Condition A / Condition B.
- conditions: the two conditions and their context functions.
- prompts / llm: the shared prompt and the Claude call that returns SQL.
- executor: run one statement read-only against PostgreSQL.
- evaluate: compare predicted and gold results (execution match).
- pipeline: answer one new question end to end.
- report / failure_analysis: compare conditions and explain failures from run logs.
"""

__version__ = "1.0.0"
