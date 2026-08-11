from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .models import Evaluation


SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    request_key TEXT PRIMARY KEY,
    study_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    domain TEXT NOT NULL,
    condition TEXT NOT NULL,
    endpoint_id TEXT NOT NULL,
    base_url TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    returned_model TEXT,
    prompt_text TEXT NOT NULL,
    prompt_sha256 TEXT NOT NULL,
    protocol_sha256 TEXT NOT NULL,
    code_sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','completed','failed','ambiguous')),
    raw_text TEXT,
    raw_path TEXT,
    raw_sha256 TEXT,
    parse_status TEXT,
    candidate TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    latency_ms REAL,
    provider_request_id TEXT,
    error TEXT,
    requested_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(study_id, item_id, condition, endpoint_id, prompt_sha256, protocol_sha256)
);

CREATE TABLE IF NOT EXISTS evaluations (
    request_key TEXT NOT NULL REFERENCES requests(request_key),
    world_id TEXT NOT NULL,
    visibility TEXT NOT NULL CHECK(visibility IN ('visible','hidden')),
    passed INTEGER NOT NULL CHECK(passed IN (0,1)),
    diagnostic TEXT NOT NULL,
    evaluator_version TEXT NOT NULL,
    PRIMARY KEY(request_key, world_id)
);

CREATE INDEX IF NOT EXISTS idx_requests_item_condition
ON requests(item_id, condition);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AmbiguousRequestError(RuntimeError):
    pass


class ExperimentStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def begin_request(self, metadata: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        key = metadata["request_key"]
        row = self.connection.execute(
            "SELECT * FROM requests WHERE request_key=?", (key,)
        ).fetchone()
        if row is not None:
            value = dict(row)
            if value["status"] == "completed":
                return "completed", value
            if value["status"] == "pending":
                self.connection.execute(
                    "UPDATE requests SET status='ambiguous', error=? WHERE request_key=?",
                    ("Found pending request during resume; automatic retry forbidden.", key),
                )
                self.connection.commit()
                value["status"] = "ambiguous"
            raise AmbiguousRequestError(
                f"Request {key} is {value['status']}; manual reconciliation required."
            )

        columns = [
            "request_key",
            "study_id",
            "item_id",
            "domain",
            "condition",
            "endpoint_id",
            "base_url",
            "requested_model",
            "prompt_text",
            "prompt_sha256",
            "protocol_sha256",
            "code_sha256",
            "status",
            "raw_path",
            "requested_at",
        ]
        values = [
            metadata["request_key"],
            metadata["study_id"],
            metadata["item_id"],
            metadata["domain"],
            metadata["condition"],
            metadata["endpoint_id"],
            metadata["base_url"],
            metadata["requested_model"],
            metadata["prompt_text"],
            metadata["prompt_sha256"],
            metadata["protocol_sha256"],
            metadata["code_sha256"],
            "pending",
            metadata["raw_path"],
            utc_now(),
        ]
        placeholders = ",".join("?" for _ in columns)
        self.connection.execute(
            f"INSERT INTO requests ({','.join(columns)}) VALUES ({placeholders})", values
        )
        self.connection.commit()
        return "new", metadata

    def complete_request(
        self,
        key: str,
        *,
        returned_model: str,
        raw_text: str,
        raw_sha256: str,
        parse_status: str,
        candidate: str | None,
        input_tokens: int,
        output_tokens: int,
        latency_ms: float,
        provider_request_id: str,
        error: str | None,
    ) -> None:
        cursor = self.connection.execute(
            """
            UPDATE requests SET
                status='completed', returned_model=?, raw_text=?, raw_sha256=?,
                parse_status=?, candidate=?, input_tokens=?, output_tokens=?,
                latency_ms=?, provider_request_id=?, error=?, completed_at=?
            WHERE request_key=? AND status='pending'
            """,
            (
                returned_model,
                raw_text,
                raw_sha256,
                parse_status,
                candidate,
                input_tokens,
                output_tokens,
                latency_ms,
                provider_request_id,
                error,
                utc_now(),
                key,
            ),
        )
        if cursor.rowcount != 1:
            self.connection.rollback()
            raise RuntimeError(f"Could not complete pending request {key}")
        self.connection.commit()

    def fail_request(self, key: str, error: str, latency_ms: float) -> None:
        self.connection.execute(
            """
            UPDATE requests SET status='failed', error=?, latency_ms=?, completed_at=?
            WHERE request_key=? AND status='pending'
            """,
            (error, latency_ms, utc_now(), key),
        )
        self.connection.commit()

    def record_evaluations(
        self,
        key: str,
        evaluations: Iterable[Evaluation],
        *,
        evaluator_version: str,
    ) -> None:
        values = [
            (
                key,
                result.world_id,
                result.visibility,
                int(result.passed),
                result.diagnostic,
                evaluator_version,
            )
            for result in evaluations
        ]
        self.connection.executemany(
            """
            INSERT OR REPLACE INTO evaluations
            (request_key, world_id, visibility, passed, diagnostic, evaluator_version)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            values,
        )
        self.connection.commit()

    def completed_count(self) -> int:
        row = self.connection.execute(
            "SELECT COUNT(*) AS n FROM requests WHERE status='completed'"
        ).fetchone()
        return int(row["n"])

    def status_counts(self) -> dict[str, int]:
        rows = self.connection.execute(
            "SELECT status, COUNT(*) AS n FROM requests GROUP BY status"
        ).fetchall()
        return {str(row["status"]): int(row["n"]) for row in rows}

    def request_rows(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM requests ORDER BY item_id, condition"
        ).fetchall()
        return [dict(row) for row in rows]

    def evaluation_rows(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM evaluations ORDER BY request_key, world_id"
        ).fetchall()
        return [dict(row) for row in rows]

