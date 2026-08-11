from __future__ import annotations

import re
import sqlite3
from typing import Any


IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
FORBIDDEN_SQL = re.compile(
    r"\b(ALTER|ATTACH|CREATE|DELETE|DETACH|DROP|INSERT|PRAGMA|REINDEX|REPLACE|"
    r"TRIGGER|UPDATE|VACUUM)\b",
    re.IGNORECASE,
)


class SqlSafetyError(ValueError):
    pass


def evaluate_sql(
    candidate: str,
    tables: dict[str, Any],
    *,
    max_virtual_machine_steps: int,
) -> list[list[Any]]:
    sql = candidate.strip()
    if not re.match(r"^(SELECT|WITH)\b", sql, re.IGNORECASE):
        raise SqlSafetyError("Only a read-only SELECT or WITH query is allowed.")
    if FORBIDDEN_SQL.search(sql):
        raise SqlSafetyError("A forbidden SQL keyword was detected.")
    if "--" in sql or "/*" in sql or "*/" in sql:
        raise SqlSafetyError("SQL comments are forbidden.")
    without_trailing = sql[:-1] if sql.endswith(";") else sql
    if ";" in without_trailing:
        raise SqlSafetyError("Exactly one SQL statement is allowed.")

    connection = sqlite3.connect(":memory:")
    try:
        for table_name, table in tables.items():
            _validate_identifier(table_name)
            columns = table["columns"]
            rows = table["rows"]
            for column in columns:
                _validate_identifier(column)
            column_sql = ", ".join(f'"{column}"' for column in columns)
            connection.execute(f'CREATE TABLE "{table_name}" ({column_sql})')
            if rows:
                placeholders = ", ".join("?" for _ in columns)
                connection.executemany(
                    f'INSERT INTO "{table_name}" VALUES ({placeholders})', rows
                )
        connection.set_progress_handler(lambda: 1, max_virtual_machine_steps)
        cursor = connection.execute(sql)
        return [list(row) for row in cursor.fetchall()]
    except sqlite3.Error as exc:
        raise SqlSafetyError(f"SQLite rejected or aborted the query: {exc}") from exc
    finally:
        connection.close()


def _validate_identifier(value: str) -> None:
    if not IDENTIFIER.fullmatch(value):
        raise SqlSafetyError(f"Unsafe benchmark identifier: {value!r}")

