"""Prompts shared by both text-to-SQL conditions.

The system prompt stays fixed. Experiments differ only by the schema
context placed in the user message.
"""

SYSTEM_PROMPT = (
    "You are a PostgreSQL expert. "
    "Return one PostgreSQL SELECT query that answers the question, "
    "using only the tables and columns in the given schema. "
    "Return only the SQL."
)


def build_messages(question: str, context: str) -> tuple[str, list[dict]]:
    """Return the system prompt and a single user message.

    The user message holds the schema text and the question. No other
    instructions are added here, so both conditions see the same prompt.
    """
    content = f"Schema:\n{context}\n\nQuestion: {question}"
    messages = [{"role": "user", "content": content}]
    return SYSTEM_PROMPT, messages
