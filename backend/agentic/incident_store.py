
"""SAGIR Phase 5.5.3 - Persistent incident outcome tracking.

An incident can contain multiple recommendations and executions.
Incident records and their history are stored in the existing
SQLite approval database.

No response actions are executed by this module.
"""

import json
import sqlite3
import uuid
import ipaddress

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend.agentic.approval_store import DEFAULT_DB_PATH


VALID_INCIDENT_STATUSES = {
    "open",
    "under_investigation",
    "resolved",
    "unresolved",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open the existing SAGIR SQLite database."""

    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(str(path), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 10000")

    return connection


def _validate_ip(source_ip: str) -> str:
    """Validate and normalize an IPv4 or IPv6 address."""

    if not isinstance(source_ip, str) or not source_ip.strip():
        raise ValueError("source_ip is required")

    try:
        return str(ipaddress.ip_address(source_ip.strip()))
    except ValueError as exc:
        raise ValueError("source_ip must be a valid IP address") from exc


def _validate_text(
    value: str,
    field_name: str,
    max_length: int,
) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required")

    value = value.strip()

    if len(value) > max_length:
        raise ValueError(
            f"{field_name} cannot exceed {max_length} characters"
        )

    return value


def initialize_incident_db(
    db_path: Optional[Path] = None,
) -> None:
    """Create incident tables and indexes without deleting existing data."""

    connection = _connect(db_path)

    try:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS incidents (
                incident_id TEXT PRIMARY KEY,
                source_ip TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN (
                        'open',
                        'under_investigation',
                        'resolved',
                        'unresolved'
                    )
                ),
                verification_status TEXT,
                resolution_details TEXT,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS incident_recommendations (
                incident_id TEXT NOT NULL,
                recommendation_id TEXT NOT NULL,
                linked_at TEXT NOT NULL,
                PRIMARY KEY (incident_id, recommendation_id),
                FOREIGN KEY (incident_id)
                    REFERENCES incidents(incident_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS incident_executions (
                incident_id TEXT NOT NULL,
                execution_id TEXT NOT NULL,
                linked_at TEXT NOT NULL,
                PRIMARY KEY (incident_id, execution_id),
                FOREIGN KEY (incident_id)
                    REFERENCES incidents(incident_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS incident_history (
                history_id TEXT PRIMARY KEY,
                incident_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL,
                details_json TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                FOREIGN KEY (incident_id)
                    REFERENCES incidents(incident_id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS
                idx_incidents_source_ip
                ON incidents(source_ip);

            CREATE INDEX IF NOT EXISTS
                idx_incidents_status
                ON incidents(status);

            CREATE INDEX IF NOT EXISTS
                idx_incident_history_incident
                ON incident_history(incident_id);

            CREATE INDEX IF NOT EXISTS
                idx_incident_recommendations_recommendation
                ON incident_recommendations(recommendation_id);

            CREATE INDEX IF NOT EXISTS
                idx_incident_executions_execution
                ON incident_executions(execution_id);
        """)

        connection.commit()

    finally:
        connection.close()


def _add_history(
    connection: sqlite3.Connection,
    incident_id: str,
    event_type: str,
    actor: str,
    details: dict[str, Any],
) -> None:
    """Add one incident history entry inside the current transaction."""

    connection.execute(
        """
        INSERT INTO incident_history (
            history_id,
            incident_id,
            event_type,
            actor,
            details_json,
            occurred_at
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            f"IH-{uuid.uuid4().hex[:16]}",
            incident_id,
            event_type,
            actor,
            json.dumps(details, sort_keys=True),
            _utc_now(),
        ),
    )


def create_incident(
    source_ip: str,
    description: str,
    created_by: str,
    recommendation_ids: Optional[list[str]] = None,
    execution_ids: Optional[list[str]] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Create an incident and optionally link recommendations/executions."""

    source_ip = _validate_ip(source_ip)
    description = _validate_text(
        description,
        "description",
        4000,
    )
    created_by = _validate_text(
        created_by,
        "created_by",
        100,
    )

    recommendation_ids = recommendation_ids or []
    execution_ids = execution_ids or []

    if not isinstance(recommendation_ids, list):
        raise ValueError("recommendation_ids must be a list")

    if not isinstance(execution_ids, list):
        raise ValueError("execution_ids must be a list")

    recommendation_ids = [
        _validate_text(item, "recommendation_id", 100)
        for item in recommendation_ids
    ]

    execution_ids = [
        _validate_text(item, "execution_id", 100)
        for item in execution_ids
    ]

    if len(set(recommendation_ids)) != len(recommendation_ids):
        raise ValueError("Duplicate recommendation IDs are not allowed")

    if len(set(execution_ids)) != len(execution_ids):
        raise ValueError("Duplicate execution IDs are not allowed")

    initialize_incident_db(db_path)

    incident_id = f"INC-{uuid.uuid4().hex[:16]}"
    now = _utc_now()

    connection = _connect(db_path)

    try:
        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            INSERT INTO incidents (
                incident_id,
                source_ip,
                description,
                status,
                verification_status,
                resolution_details,
                created_by,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                source_ip,
                description,
                "open",
                None,
                None,
                created_by,
                now,
                now,
            ),
        )

        for recommendation_id in recommendation_ids:
            connection.execute(
                """
                INSERT INTO incident_recommendations (
                    incident_id,
                    recommendation_id,
                    linked_at
                )
                VALUES (?, ?, ?)
                """,
                (incident_id, recommendation_id, now),
            )

        for execution_id in execution_ids:
            connection.execute(
                """
                INSERT INTO incident_executions (
                    incident_id,
                    execution_id,
                    linked_at
                )
                VALUES (?, ?, ?)
                """,
                (incident_id, execution_id, now),
            )

        _add_history(
            connection,
            incident_id,
            "incident_created",
            created_by,
            {
                "source_ip": source_ip,
                "recommendation_ids": recommendation_ids,
                "execution_ids": execution_ids,
            },
        )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return get_incident(incident_id, db_path)


def get_incident(
    incident_id: str,
    db_path: Optional[Path] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve one incident with linked records and history."""

    incident_id = _validate_text(
        incident_id,
        "incident_id",
        100,
    )

    initialize_incident_db(db_path)

    connection = _connect(db_path)

    try:
        incident_row = connection.execute(
            """
            SELECT *
            FROM incidents
            WHERE incident_id = ?
            """,
            (incident_id,),
        ).fetchone()

        if incident_row is None:
            return None

        incident = dict(incident_row)

        recommendation_rows = connection.execute(
            """
            SELECT recommendation_id
            FROM incident_recommendations
            WHERE incident_id = ?
            ORDER BY linked_at
            """,
            (incident_id,),
        ).fetchall()

        execution_rows = connection.execute(
            """
            SELECT execution_id
            FROM incident_executions
            WHERE incident_id = ?
            ORDER BY linked_at
            """,
            (incident_id,),
        ).fetchall()

        history_rows = connection.execute(
            """
            SELECT *
            FROM incident_history
            WHERE incident_id = ?
            ORDER BY occurred_at, history_id
            """,
            (incident_id,),
        ).fetchall()

        incident["recommendation_ids"] = [
            row["recommendation_id"]
            for row in recommendation_rows
        ]

        incident["execution_ids"] = [
            row["execution_id"]
            for row in execution_rows
        ]

        incident["history"] = []

        for row in history_rows:
            item = dict(row)
            item["details"] = json.loads(
                item.pop("details_json")
            )
            incident["history"].append(item)

        return incident

    finally:
        connection.close()


def list_incidents(
    status: Optional[str] = None,
    source_ip: Optional[str] = None,
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """List incidents with optional status and source IP filters."""

    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")

    if status is not None:
        status = status.strip()

        if status not in VALID_INCIDENT_STATUSES:
            raise ValueError("Invalid incident status")

    if source_ip is not None:
        source_ip = _validate_ip(source_ip)

    initialize_incident_db(db_path)

    conditions = []
    parameters: list[Any] = []

    if status is not None:
        conditions.append("status = ?")
        parameters.append(status)

    if source_ip is not None:
        conditions.append("source_ip = ?")
        parameters.append(source_ip)

    where_clause = ""

    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    parameters.append(limit)

    connection = _connect(db_path)

    try:
        rows = connection.execute(
            f"""
            SELECT incident_id
            FROM incidents
            {where_clause}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            parameters,
        ).fetchall()

    finally:
        connection.close()

    results = []

    for row in rows:
        incident = get_incident(row["incident_id"], db_path)

        if incident is not None:
            results.append(incident)

    return results


def update_incident_status(
    incident_id: str,
    status: str,
    actor: str,
    verification_status: Optional[str] = None,
    resolution_details: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Update incident outcome and record its history."""

    incident_id = _validate_text(
        incident_id,
        "incident_id",
        100,
    )
    actor = _validate_text(actor, "actor", 100)

    if not isinstance(status, str):
        raise ValueError("Invalid incident status")

    status = status.strip()

    if status not in VALID_INCIDENT_STATUSES:
        raise ValueError("Invalid incident status")

    if verification_status is not None:
        verification_status = _validate_text(
            verification_status,
            "verification_status",
            100,
        )

    if resolution_details is not None:
        if not isinstance(resolution_details, str):
            raise ValueError("resolution_details must be text")

        resolution_details = resolution_details.strip()

        if len(resolution_details) > 4000:
            raise ValueError(
                "resolution_details cannot exceed 4000 characters"
            )

    initialize_incident_db(db_path)

    connection = _connect(db_path)

    try:
        connection.execute("BEGIN IMMEDIATE")

        existing = connection.execute(
            """
            SELECT status
            FROM incidents
            WHERE incident_id = ?
            """,
            (incident_id,),
        ).fetchone()

        if existing is None:
            raise LookupError("Incident not found")

        previous_status = existing["status"]
        now = _utc_now()

        connection.execute(
            """
            UPDATE incidents
            SET
                status = ?,
                verification_status = COALESCE(
                    ?, verification_status
                ),
                resolution_details = COALESCE(
                    ?, resolution_details
                ),
                updated_at = ?
            WHERE incident_id = ?
            """,
            (
                status,
                verification_status,
                resolution_details,
                now,
                incident_id,
            ),
        )

        _add_history(
            connection,
            incident_id,
            "incident_status_updated",
            actor,
            {
                "previous_status": previous_status,
                "new_status": status,
                "verification_status": verification_status,
                "resolution_details": resolution_details,
            },
        )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return get_incident(incident_id, db_path)


def add_incident_note(
    incident_id: str,
    note: str,
    actor: str,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Add an investigation note to incident history."""

    incident_id = _validate_text(
        incident_id,
        "incident_id",
        100,
    )
    note = _validate_text(note, "note", 4000)
    actor = _validate_text(actor, "actor", 100)

    initialize_incident_db(db_path)

    connection = _connect(db_path)

    try:
        connection.execute("BEGIN IMMEDIATE")

        existing = connection.execute(
            """
            SELECT incident_id
            FROM incidents
            WHERE incident_id = ?
            """,
            (incident_id,),
        ).fetchone()

        if existing is None:
            raise LookupError("Incident not found")

        _add_history(
            connection,
            incident_id,
            "investigation_note_added",
            actor,
            {"note": note},
        )

        connection.execute(
            """
            UPDATE incidents
            SET updated_at = ?
            WHERE incident_id = ?
            """,
            (_utc_now(), incident_id),
        )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return get_incident(incident_id, db_path)


def link_recommendation(
    incident_id: str,
    recommendation_id: str,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Link another recommendation to an existing incident."""

    incident_id = _validate_text(
        incident_id,
        "incident_id",
        100,
    )
    recommendation_id = _validate_text(
        recommendation_id,
        "recommendation_id",
        100,
    )

    initialize_incident_db(db_path)

    connection = _connect(db_path)

    try:
        connection.execute("BEGIN IMMEDIATE")

        exists = connection.execute(
            """
            SELECT incident_id
            FROM incidents
            WHERE incident_id = ?
            """,
            (incident_id,),
        ).fetchone()

        if exists is None:
            raise LookupError("Incident not found")

        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO incident_recommendations (
                incident_id,
                recommendation_id,
                linked_at
            )
            VALUES (?, ?, ?)
            """,
            (incident_id, recommendation_id, _utc_now()),
        )

        if cursor.rowcount == 1:
            _add_history(
                connection,
                incident_id,
                "recommendation_linked",
                "system",
                {"recommendation_id": recommendation_id},
            )

            connection.execute(
                """
                UPDATE incidents
                SET updated_at = ?
                WHERE incident_id = ?
                """,
                (_utc_now(), incident_id),
            )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return get_incident(incident_id, db_path)


def link_execution(
    incident_id: str,
    execution_id: str,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Link another execution to an existing incident."""

    incident_id = _validate_text(
        incident_id,
        "incident_id",
        100,
    )
    execution_id = _validate_text(
        execution_id,
        "execution_id",
        100,
    )

    initialize_incident_db(db_path)

    connection = _connect(db_path)

    try:
        connection.execute("BEGIN IMMEDIATE")

        exists = connection.execute(
            """
            SELECT incident_id
            FROM incidents
            WHERE incident_id = ?
            """,
            (incident_id,),
        ).fetchone()

        if exists is None:
            raise LookupError("Incident not found")

        cursor = connection.execute(
            """
            INSERT OR IGNORE INTO incident_executions (
                incident_id,
                execution_id,
                linked_at
            )
            VALUES (?, ?, ?)
            """,
            (incident_id, execution_id, _utc_now()),
        )

        if cursor.rowcount == 1:
            _add_history(
                connection,
                incident_id,
                "execution_linked",
                "system",
                {"execution_id": execution_id},
            )

            connection.execute(
                """
                UPDATE incidents
                SET updated_at = ?
                WHERE incident_id = ?
                """,
                (_utc_now(), incident_id),
            )

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    return get_incident(incident_id, db_path)
