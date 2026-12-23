
"""SAGIR Phase 5.3 and 5.4 - Controlled response execution.

Only approved recommendations can be processed.
All supported actions are simulated.
No host, firewall, account, or network changes occur.

Phase 5.4 audit logging records:
- Execution requests
- Completed executions
- Rejected requests
- Execution failures
- Duplicate execution attempts

Audit events include the system actor and source IP when available.
"""

import json
import sqlite3
import uuid

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.agentic.approval_store import (
    DEFAULT_DB_PATH,
    initialize_approval_db,
)

from backend.agentic.audit_store import record_audit_event


SUPPORTED_ACTIONS = {
    "review_network_activity",
    "review_authentication_activity",
    "review_resource_access",
    "manual_investigation",
}


class ExecutionError(Exception):
    """Base exception for response execution errors."""


class ApprovalRequiredError(ExecutionError):
    """Raised when a recommendation is not approved."""


class UnsupportedActionError(ExecutionError):
    """Raised when an action is not supported."""


def _utc_now() -> str:
    """Return the current UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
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


def _record_execution_audit(
    event_type: str,
    recommendation_id: str,
    execution_id: str | None = None,
    details: dict[str, Any] | None = None,
    source_ip: str | None = None,
    db_path: Path | None = None,
) -> None:
    """Record an execution-related audit event.

    The actor is recorded as 'system' because this execution
    workflow does not authenticate the API caller.
    """

    record_audit_event(
        event_type=event_type,
        recommendation_id=recommendation_id,
        execution_id=execution_id,
        actor="system",
        source_ip=source_ip,
        details=details or {},
        db_path=db_path,
    )


def initialize_execution_db(
    db_path: Path | None = None,
) -> None:
    """Create the response execution table if it does not exist."""

    connection = _connect(db_path)

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS response_executions (
                execution_id TEXT PRIMARY KEY,
                recommendation_id TEXT NOT NULL UNIQUE,
                execution_status TEXT NOT NULL,
                execution_mode TEXT NOT NULL,
                action_type TEXT NOT NULL,
                result_json TEXT NOT NULL,
                started_at TEXT NOT NULL,
                completed_at TEXT NOT NULL
            )
        """)

        connection.commit()

    finally:
        connection.close()


def get_execution(
    recommendation_id: str,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Retrieve an existing execution result."""

    if not recommendation_id or not recommendation_id.strip():
        raise ValueError("recommendation_id is required")

    recommendation_id = recommendation_id.strip()

    initialize_execution_db(db_path)

    connection = _connect(db_path)

    try:
        row = connection.execute(
            """
            SELECT *
            FROM response_executions
            WHERE recommendation_id = ?
            """,
            (recommendation_id,),
        ).fetchone()

        if row is None:
            return None

        result = dict(row)

        result["result"] = json.loads(
            result.pop("result_json")
        )

        return result

    finally:
        connection.close()


def execute_dry_run(
    recommendation_id: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Simulate one approved response recommendation exactly once.

    This function never executes operating-system, firewall,
    account-management, or network commands.
    """

    if not recommendation_id or not recommendation_id.strip():
        raise ValueError("recommendation_id is required")

    recommendation_id = recommendation_id.strip()

    # Initialize both database tables.
    initialize_approval_db(db_path)
    initialize_execution_db(db_path)

    # Retrieve source IP before recording the request.
    # This read happens outside the execution transaction.
    # The approval status will be checked again inside the transaction.
    context_connection = _connect(db_path)

    try:
        approval_context = context_connection.execute(
            """
            SELECT source_ip
            FROM response_approvals
            WHERE recommendation_id = ?
            """,
            (recommendation_id,),
        ).fetchone()

        source_ip = (
            approval_context["source_ip"]
            if approval_context is not None
            else None
        )

    finally:
        context_connection.close()

    # Record that an execution request was received.
    _record_execution_audit(
        event_type="execution_requested",
        recommendation_id=recommendation_id,
        source_ip=source_ip,
        details={
            "execution_mode": "dry_run",
        },
        db_path=db_path,
    )

    connection = _connect(db_path)

    try:
        # Serialize execution attempts to prevent concurrent duplicates.
        connection.execute("BEGIN IMMEDIATE")

        # Retrieve and recheck the approval record.
        approval = connection.execute(
            """
            SELECT
                recommendation_id,
                source_ip,
                status,
                recommendation_json
            FROM response_approvals
            WHERE recommendation_id = ?
            """,
            (recommendation_id,),
        ).fetchone()

        if approval is None:
            connection.rollback()

            _record_execution_audit(
                event_type="execution_rejected",
                recommendation_id=recommendation_id,
                details={
                    "reason": "approval_record_not_found",
                },
                db_path=db_path,
            )

            raise LookupError("Approval record not found")

        # Use the authoritative source IP from the transaction.
        source_ip = approval["source_ip"]

        # Only approved recommendations can be executed.
        if approval["status"] != "approved":
            connection.rollback()

            _record_execution_audit(
                event_type="execution_rejected",
                recommendation_id=recommendation_id,
                source_ip=source_ip,
                details={
                    "reason": "approval_not_granted",
                    "approval_status": approval["status"],
                },
                db_path=db_path,
            )

            raise ApprovalRequiredError(
                "Only approved recommendations can be executed"
            )

        recommendation = json.loads(
            approval["recommendation_json"]
        )

        # Validate human approval requirement.
        if recommendation.get("requires_human_approval") is not True:
            connection.rollback()

            _record_execution_audit(
                event_type="execution_rejected",
                recommendation_id=recommendation_id,
                source_ip=source_ip,
                details={
                    "reason": "human_approval_requirement_missing",
                },
                db_path=db_path,
            )

            raise ApprovalRequiredError(
                "Recommendation must require human approval"
            )

        # Only recommendation-only items are eligible.
        if recommendation.get("execution_mode") != "recommendation_only":
            connection.rollback()

            _record_execution_audit(
                event_type="execution_rejected",
                recommendation_id=recommendation_id,
                source_ip=source_ip,
                details={
                    "reason": "invalid_execution_mode",
                },
                db_path=db_path,
            )

            raise ApprovalRequiredError(
                "Recommendation is not eligible for dry-run execution"
            )

        # Validate action type.
        action_type = recommendation.get("action_type")

        if action_type not in SUPPORTED_ACTIONS:
            connection.rollback()

            _record_execution_audit(
                event_type="execution_rejected",
                recommendation_id=recommendation_id,
                source_ip=source_ip,
                details={
                    "reason": "unsupported_action",
                    "action_type": str(action_type),
                },
                db_path=db_path,
            )

            raise UnsupportedActionError(
                "Unsupported response action"
            )

        # Check whether this recommendation was already executed.
        existing = connection.execute(
            """
            SELECT *
            FROM response_executions
            WHERE recommendation_id = ?
            """,
            (recommendation_id,),
        ).fetchone()

        if existing is not None:
            result = dict(existing)

            result["result"] = json.loads(
                result.pop("result_json")
            )

            result["duplicate_request"] = True

            connection.commit()

            # Record the repeated execution attempt.
            _record_execution_audit(
                event_type="duplicate_execution_attempt",
                recommendation_id=recommendation_id,
                execution_id=result["execution_id"],
                source_ip=source_ip,
                details={
                    "execution_status": result["execution_status"],
                    "message": (
                        "Existing execution returned; "
                        "no new execution created."
                    ),
                },
                db_path=db_path,
            )

            return result

        # Start the dry-run simulation.
        execution_id = f"EXEC-{uuid.uuid4().hex[:16]}"
        started_at = _utc_now()

        # Simulation only: no actual system action is performed.
        simulated_result = {
            "simulated": True,
            "action_type": action_type,
            "recommendation_id": recommendation_id,
            "message": (
                f"Dry-run simulation completed for action: {action_type}."
            ),
            "system_changed": False,
            "network_changed": False,
            "firewall_changed": False,
        }

        completed_at = _utc_now()

        # Persist the execution result.
        connection.execute(
            """
            INSERT INTO response_executions (
                execution_id,
                recommendation_id,
                execution_status,
                execution_mode,
                action_type,
                result_json,
                started_at,
                completed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                execution_id,
                recommendation_id,
                "dry_run_completed",
                "dry_run",
                action_type,
                json.dumps(
                    simulated_result,
                    sort_keys=True,
                ),
                started_at,
                completed_at,
            ),
        )

        connection.commit()

        execution_result = {
            "execution_id": execution_id,
            "recommendation_id": recommendation_id,
            "execution_status": "dry_run_completed",
            "execution_mode": "dry_run",
            "action_type": action_type,
            "started_at": started_at,
            "completed_at": completed_at,
            "duplicate_request": False,
            "result": simulated_result,
        }

    except (
        LookupError,
        ApprovalRequiredError,
        UnsupportedActionError,
    ):
        # These rejection events were already recorded above.
        raise

    except Exception as exc:
        connection.rollback()

        # Record an unexpected execution failure.
        _record_execution_audit(
            event_type="execution_failed",
            recommendation_id=recommendation_id,
            source_ip=source_ip,
            details={
                "error_type": type(exc).__name__,
                "message": (
                    "An unexpected error occurred during "
                    "dry-run execution."
                ),
            },
            db_path=db_path,
        )

        raise

    finally:
        connection.close()

    # Record completion after the execution transaction is committed.
    _record_execution_audit(
        event_type="execution_completed",
        recommendation_id=recommendation_id,
        execution_id=execution_result["execution_id"],
        source_ip=source_ip,
        details={
            "execution_status": execution_result["execution_status"],
            "execution_mode": execution_result["execution_mode"],
            "action_type": execution_result["action_type"],
            "simulated": True,
            "system_changed": False,
            "network_changed": False,
            "firewall_changed": False,
        },
        db_path=db_path,
    )

    return execution_result
