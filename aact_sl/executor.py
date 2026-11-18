"""Run one read-only SQL statement against the local AACT database."""

import os
import time
from dataclasses import dataclass

import psycopg


@dataclass
class ExecResult:
    """What happened when we ran one statement.

    ok is False when PostgreSQL rejected the SQL. rows and columns are
    filled only on success. truncated is True when the result had more
    rows than max_rows, so rows is only the first part.
    """

    ok: bool
    rows: list[tuple] | None
    columns: list[str] | None
    error: str | None
    truncated: bool
    elapsed_ms: float


def run_sql(sql: str, timeout_s: float = 30.0, max_rows: int = 10_000) -> ExecResult:
    """Execute one statement and return its rows, or the database error.

    The connection string comes from the AACT_DSN environment variable,
    or "dbname=aact" when that variable is unset. The statement runs
    inside a read-only transaction that is always rolled back. Failing
    to connect raises; a bad query is returned as ExecResult(ok=False).
    """
    dsn = os.environ.get("AACT_DSN", "dbname=aact")
    statement = _single_statement(sql)

    # Connect outside the query try/except. A database that is down must
    # stop the run, not look like a wrong answer.
    conn = psycopg.connect(dsn)
    started = time.perf_counter()
    try:
        # psycopg opens the transaction with BEGIN READ ONLY.
        # Do not use `with psycopg.connect(...)`: that context manager
        # commits when the block ends normally. We roll back instead.
        conn.read_only = True
        with conn.cursor() as cur:
            # true = this timeout lasts only for the current transaction.
            # The value is milliseconds. SET does not accept parameters,
            # so set_config is used instead.
            timeout_ms = str(int(timeout_s * 1000))
            cur.execute(
                "SELECT set_config('statement_timeout', %s, true)",
                (timeout_ms,),
            )
            cur.fetchone()
            cur.execute(statement)
            columns, rows, truncated = _read_rows(cur, max_rows)
        return ExecResult(
            ok=True,
            rows=rows,
            columns=columns,
            error=None,
            truncated=truncated,
            elapsed_ms=_elapsed_ms(started),
        )
    except psycopg.Error as exc:
        # Syntax errors, missing columns, timeouts, and rejected writes.
        message = str(exc).strip() or exc.__class__.__name__
        return ExecResult(
            ok=False,
            rows=None,
            columns=None,
            error=message,
            truncated=False,
            elapsed_ms=_elapsed_ms(started),
        )
    finally:
        # Never commit. Rollback is a no-op if no transaction was opened.
        conn.rollback()
        conn.close()


def _single_statement(sql: str) -> str:
    """Drop surrounding whitespace and one trailing semicolon."""
    text = sql.strip()
    if text.endswith(";"):
        text = text[:-1].rstrip()
    return text


def _read_rows(
    cur: psycopg.Cursor, max_rows: int
) -> tuple[list[str], list[tuple], bool]:
    """Keep at most max_rows. One extra fetched row means we cut the result."""
    if cur.description is None:
        return [], [], False
    columns = [col.name for col in cur.description]
    fetched = cur.fetchmany(max_rows + 1)
    truncated = len(fetched) > max_rows
    rows = [tuple(row) for row in fetched[:max_rows]]
    return columns, rows, truncated


def _elapsed_ms(started: float) -> float:
    """Milliseconds since started, measured with a monotonic clock."""
    return (time.perf_counter() - started) * 1000.0
