
"""SAGIR Phase 5.2 - Persistent human approval storage.

Uses SQLite to persist response recommendations and approval decisions.
This module does not execute response actions.
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


DEFAULT_DB_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "approvals.db"
)

VALID_DECISIONS = {"approved", "rejected"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open a SQLite connection and configure safe defaults."""

    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        str(path),
        timeout=10,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")

    return connection


def initialize_approval_db(
    db_path: Optional[Path] = None,
) -> None:
    """Create the approval table if it does not exist."""

    with _connect(db_path) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS response_approvals (
                recommendation_id TEXT PRIMARY KEY,
                source_ip TEXT NOT NULL,
                recommendation_json TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK(status IN ('pending', 'approved', 'rejected')),
                submitted_by TEXT NOT NULL,
                submitted_at TEXT NOT NULL,
                reviewer_id TEXT,
                decision_reason TEXT,
                decided_at TEXT
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_response_approvals_status
            ON response_approvals(status)
        """)

        connection.commit()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a database row to a response dictionary."""

    result = dict(row)
    result["recommendation"] = json.loads(
        result.pop("recommendation_json")
    )
    return result


def submit_recommendation(
    recommendation: dict[str, Any],
    submitted_by: str,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Save a recommendation as pending approval.

    Submitting the same recommendation ID again returns the existing
    approval record instead of creating a duplicate.
    """

    recommendation_id = str(
        recommendation.get("recommendation_id", "")
    ).strip()

    source_ip = str(recommendation.get("source_ip", "")).strip()
    submitted_by = submitted_by.strip()

    if not recommendation_id:
        raise ValueError("recommendation_id is required")

    if not source_ip:
        raise ValueError("source_ip is required")

    if not submitted_by:
        raise ValueError("submitted_by is required")

    if recommendation.get("requires_human_approval") is not True:
        raise ValueError("Recommendation must require human approval")

    if recommendation.get("execution_mode") != "recommendation_only":
        raise ValueError("Only recommendation-only items can be submitted")

    initialize_approval_db(db_path)

    now = _utc_now()
    recommendation_json = json.dumps(
        recommendation,
        sort_keys=True,
        separators=(",", ":"),
    )

    with _connect(db_path) as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO response_approvals (
                recommendation_id,
                source_ip,
                recommendation_json,
                status,
                submitted_by,
                submitted_at
            )
            VALUES (?, ?, ?, 'pending', ?, ?)
            """,
            (
                recommendation_id,
                source_ip,
                recommendation_json,
                submitted_by,
                now,
            ),
        )

        row = connection.execute(
            """
            SELECT *
            FROM response_approvals
            WHERE recommendation_id = ?
            """,
            (recommendation_id,),
        ).fetchone()

        connection.commit()

    if row is None:
        raise RuntimeError("Unable to retrieve submitted approval")

    return _row_to_dict(row)


def get_approval(
    recommendation_id: str,
    db_path: Optional[Path] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve one approval record."""

    initialize_approval_db(db_path)

    with _connect(db_path) as connection:
        row = connection.execute(
            """
            SELECT *
            FROM response_approvals
            WHERE recommendation_id = ?
            """,
            (recommendation_id,),
        ).fetchone()

    return _row_to_dict(row) if row else None


def list_approvals(
    status: Optional[str] = None,
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """List approval records, optionally filtered by status."""

    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")

    if status is not None and status not in {
        "pending",
        "approved",
        "rejected",
    }:
        raise ValueError("Invalid approval status")

    initialize_approval_db(db_path)

    with _connect(db_path) as connection:
        if status:
            rows = connection.execute(
                """
                SELECT *
                FROM response_approvals
                WHERE status = ?
                ORDER BY submitted_at DESC
                LIMIT ?
                """,
                (status, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT *
                FROM response_approvals
                ORDER BY submitted_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    return [_row_to_dict(row) for row in rows]


def decide_approval(
    recommendation_id: str,
    decision: str,
    reviewer_id: str,
    reason: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Approve or reject a pending recommendation exactly once."""

    decision = decision.strip().lower()
    reviewer_id = reviewer_id.strip()
    reason = reason.strip()

    if decision not in VALID_DECISIONS:
        raise ValueError("Decision must be approved or rejected")

    if not reviewer_id:
        raise ValueError("reviewer_id is required")

    if decision == "rejected" and not reason:
        raise ValueError("A reason is required when rejecting")

    initialize_approval_db(db_path)

    decided_at = _utc_now()

    with _connect(db_path) as connection:
        cursor = connection.execute(
            """
            UPDATE response_approvals
            SET
                status = ?,
                reviewer_id = ?,
                decision_reason = ?,
                decided_at = ?
            WHERE recommendation_id = ?
              AND status = 'pending'
            """,
            (
                decision,
                reviewer_id,
                reason,
                decided_at,
                recommendation_id,
            ),
        )

        if cursor.rowcount != 1:
            connection.rollback()

            existing = connection.execute(
                """
                SELECT *
                FROM response_approvals
                WHERE recommendation_id = ?
                """,
                (recommendation_id,),
            ).fetchone()

            if existing is None:
                raise LookupError("Approval record not found")

            raise ValueError(
                f"Approval is already {existing['status']}; "
                "decisions cannot be changed"
            )

        row = connection.execute(
            """
            SELECT *
            FROM response_approvals
            WHERE recommendation_id = ?
            """,
            (recommendation_id,),
        ).fetchone()

        connection.commit()

    if row is None:
        raise RuntimeError("Unable to retrieve approval decision")

    return _row_to_dict(row)
