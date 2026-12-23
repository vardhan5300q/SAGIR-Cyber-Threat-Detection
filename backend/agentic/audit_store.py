
"""SAGIR Phase 5.4 - Persistent response audit logging.

Stores an append-only history of response workflow events.
Uses the existing approvals SQLite database.
Does not execute response actions.
"""

import json
import sqlite3
import uuid

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend.agentic.approval_store import DEFAULT_DB_PATH


VALID_AUDIT_EVENTS = {
    "recommendation_generated",
    "approval_submitted",
    "approval_decided",
    "execution_requested",
    "execution_completed",
    "execution_failed",
    "execution_rejected",
    "duplicate_execution_attempt",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(str(path), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")

    return connection


def initialize_audit_db(
    db_path: Optional[Path] = None,
) -> None:
    """Create the audit table and indexes."""

    connection = _connect(db_path)

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS response_audit_log (
                audit_id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                recommendation_id TEXT,
                execution_id TEXT,
                actor TEXT,
                source_ip TEXT,
                occurred_at TEXT NOT NULL,
                details_json TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_response_audit_recommendation
            ON response_audit_log(recommendation_id)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_response_audit_event_type
            ON response_audit_log(event_type)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_response_audit_occurred_at
            ON response_audit_log(occurred_at)
        """)

        connection.commit()

    finally:
        connection.close()


def record_audit_event(
    event_type: str,
    recommendation_id: Optional[str] = None,
    execution_id: Optional[str] = None,
    actor: Optional[str] = None,
    source_ip: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Save one audit event."""

    event_type = str(event_type).strip()

    if event_type not in VALID_AUDIT_EVENTS:
        raise ValueError("Invalid audit event type")

    for field_name, field_value in (
        ("recommendation_id", recommendation_id),
        ("execution_id", execution_id),
        ("actor", actor),
        ("source_ip", source_ip),
    ):
        if field_value is not None:
            if not str(field_value).strip():
                raise ValueError(f"{field_name} cannot be empty")

    if details is None:
        details = {}

    if not isinstance(details, dict):
        raise ValueError("details must be a dictionary")

    try:
        details_json = json.dumps(
            details,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "details must contain JSON-serializable values"
        ) from exc

    if len(details_json.encode("utf-8")) > 16384:
        raise ValueError("Audit details cannot exceed 16 KB")

    audit_id = f"AUDIT-{uuid.uuid4().hex[:16]}"
    occurred_at = _utc_now()

    initialize_audit_db(db_path)

    connection = _connect(db_path)

    try:
        connection.execute(
            """
            INSERT INTO response_audit_log (
                audit_id,
                event_type,
                recommendation_id,
                execution_id,
                actor,
                source_ip,
                occurred_at,
                details_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                event_type,
                recommendation_id,
                execution_id,
                actor,
                source_ip,
                occurred_at,
                details_json,
            ),
        )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return {
        "audit_id": audit_id,
        "event_type": event_type,
        "recommendation_id": recommendation_id,
        "execution_id": execution_id,
        "actor": actor,
        "source_ip": source_ip,
        "occurred_at": occurred_at,
        "details": details,
    }


def list_audit_events(
    recommendation_id: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """Retrieve audit events with optional filters."""

    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")

    if recommendation_id is not None:
        recommendation_id = recommendation_id.strip()

        if not recommendation_id:
            raise ValueError("recommendation_id cannot be empty")

    if event_type is not None:
        event_type = event_type.strip()

        if event_type not in VALID_AUDIT_EVENTS:
            raise ValueError("Invalid audit event type")

    initialize_audit_db(db_path)

    conditions = []
    parameters: list[Any] = []

    if recommendation_id is not None:
        conditions.append("recommendation_id = ?")
        parameters.append(recommendation_id)

    if event_type is not None:
        conditions.append("event_type = ?")
        parameters.append(event_type)

    where_clause = ""

    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    parameters.append(limit)

    connection = _connect(db_path)

    try:
        rows = connection.execute(
            f"""
            SELECT *
            FROM response_audit_log
            {where_clause}
            ORDER BY occurred_at DESC, audit_id DESC
            LIMIT ?
            """,
            parameters,
        ).fetchall()

        results = []

        for row in rows:
            item = dict(row)
            item["details"] = json.loads(
                item.pop("details_json")
            )
            results.append(item)

        return results

    finally:
        connection.close()


def get_audit_event(
    audit_id: str,
    db_path: Optional[Path] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve one audit event."""

    audit_id = audit_id.strip()

    if not audit_id:
        raise ValueError("audit_id is required")

    initialize_audit_db(db_path)

    connection = _connect(db_path)

    try:
        row = connection.execute(
            """
            SELECT *
            FROM response_audit_log
            WHERE audit_id = ?
            """,
            (audit_id,),
        ).fetchone()

        if row is None:
            return None

        result = dict(row)

        result["details"] = json.loads(
            result.pop("details_json")
        )

        return result

    finally:
        connection.close()
