from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp

from finguard.database import ALLOWED_COLUMNS, connect

DENIED_COLUMNS = {
    "email", "phone", "address", "password", "password_hash", "ssn",
    "card_number", "pan", "ip_address", "secret", "token",
}


class UnsafeQuery(ValueError):
    """Raised when a generated query violates the read-only SQL policy."""


def validate_sql(query: str, max_rows: int = 100) -> str:
    if not isinstance(query, str) or not query.strip():
        raise UnsafeQuery("SQL query is empty.")
    max_rows = min(max(int(max_rows), 1), 500)
    try:
        statements = sqlglot.parse(query, read="sqlite")
    except sqlglot.errors.ParseError as error:
        raise UnsafeQuery(f"SQL could not be parsed: {error}") from error
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise UnsafeQuery("Only one SELECT statement is allowed.")
    tree = statements[0]
    if tree.find(exp.With) or tree.find(exp.Subquery) or tree.find(exp.Union):
        raise UnsafeQuery("CTEs, subqueries, and set operations are not allowed.")
    table_aliases = {
        table.alias_or_name.lower(): table.name.lower()
        for table in tree.find_all(exp.Table)
    }
    tables = set(table_aliases.values())
    if not tables or not tables.issubset(ALLOWED_COLUMNS):
        raise UnsafeQuery("Query references an unknown or disallowed table.")
    aliases = {
        projection.alias.lower()
        for projection in tree.expressions
        if isinstance(projection, exp.Alias)
    }

    for star in tree.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count):
            raise UnsafeQuery("Wildcard column selection is not allowed.")
    for column in tree.find_all(exp.Column):
        name = column.name.lower()
        if name in DENIED_COLUMNS or name.startswith("customer_") and name not in ALLOWED_COLUMNS.get("customers", set()):
            raise UnsafeQuery(f"Access to sensitive or unavailable column '{name}' is blocked.")
        if name == "*":
            continue
        if column.table:
            table_name = table_aliases.get(column.table.lower(), column.table.lower())
            if table_name not in tables or name not in ALLOWED_COLUMNS[table_name]:
                raise UnsafeQuery(f"Column '{column}' is not allowed.")
        elif name not in aliases and not any(name in ALLOWED_COLUMNS[table] for table in tables):
            raise UnsafeQuery(f"Column '{name}' is not allowed.")

    limit = tree.args.get("limit")
    if limit is None or not isinstance(limit.expression, exp.Literal) or not limit.expression.is_int:
        tree = tree.limit(max_rows, copy=False)
    else:
        tree = tree.limit(min(int(limit.expression.this), max_rows), copy=False)
    return tree.sql(dialect="sqlite")


def execute_readonly(
    path: str | Path,
    query: str,
    *,
    max_rows: int = 100,
    timeout_seconds: float = 1.0,
) -> dict[str, Any]:
    max_rows = min(max(int(max_rows), 1), 500)
    timeout_seconds = min(max(float(timeout_seconds), 0.001), 30.0)
    safe_query = validate_sql(query, max_rows=max_rows)
    connection = connect(path, readonly=True, timeout=min(timeout_seconds, 3.0))
    started = time.monotonic()
    connection.set_progress_handler(
        lambda: 1 if time.monotonic() - started > timeout_seconds else 0,
        1000,
    )
    connection.set_authorizer(_read_only_authorizer)
    try:
        cursor = connection.execute(safe_query)
        rows = [dict(row) for row in cursor.fetchall()]
        return {"sql": safe_query, "columns": [item[0] for item in cursor.description or []], "rows": rows}
    except sqlite3.OperationalError as error:
        if "interrupted" in str(error).lower():
            raise TimeoutError("SQL query exceeded the execution time limit.") from error
        raise
    finally:
        connection.close()


def _read_only_authorizer(
    action: int, arg1: str | None, arg2: str | None,
    database: str | None, trigger: str | None,
) -> int:
    allowed = {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_RECURSIVE,
    }
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY

