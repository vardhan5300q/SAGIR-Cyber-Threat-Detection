
import json
import sqlite3

import pytest

from backend.agentic.response_executor import (
    execute_dry_run,
    get_execution,
    ApprovalRequiredError,
    UnsupportedActionError,
)

from backend.agentic.approval_store import (
    initialize_approval_db,
    submit_recommendation,
    decide_approval,
)


def create_recommendation(
    recommendation_id="REC-TEST-001",
    action_type="review_network_activity",
):
    return {
        "recommendation_id": recommendation_id,
        "source_ip": "192.168.1.100",
        "action_type": action_type,
        "requires_human_approval": True,
        "execution_mode": "recommendation_only",
        "title": "Test response recommendation",
    }


def create_approval(
    db_path,
    recommendation_id="REC-TEST-001",
    action_type="review_network_activity",
    decision="approved",
):
    initialize_approval_db(db_path)

    recommendation = create_recommendation(
        recommendation_id,
        action_type,
    )

    submit_recommendation(
        recommendation=recommendation,
        submitted_by="test_admin",
        db_path=db_path,
    )

    if decision in {"approved", "rejected"}:
        decide_approval(
            recommendation_id=recommendation_id,
            decision=decision,
            reviewer_id="test_reviewer",
            reason="Test decision" if decision == "rejected" else "",
            db_path=db_path,
        )


def test_approved_recommendation_executes_dry_run(tmp_path):
    db_path = tmp_path / "approvals.db"
    create_approval(db_path)

    result = execute_dry_run(
        "REC-TEST-001",
        db_path=db_path,
    )

    assert result["execution_status"] == "dry_run_completed"
    assert result["execution_mode"] == "dry_run"
    assert result["duplicate_request"] is False
    assert result["result"]["simulated"] is True


def test_pending_recommendation_is_blocked(tmp_path):
    db_path = tmp_path / "approvals.db"
    create_approval(
        db_path,
        decision=None,
    )

    with pytest.raises(ApprovalRequiredError):
        execute_dry_run("REC-TEST-001", db_path=db_path)


def test_rejected_recommendation_is_blocked(tmp_path):
    db_path = tmp_path / "approvals.db"
    create_approval(
        db_path,
        decision="rejected",
    )

    with pytest.raises(ApprovalRequiredError):
        execute_dry_run("REC-TEST-001", db_path=db_path)


def test_unknown_recommendation_is_blocked(tmp_path):
    db_path = tmp_path / "approvals.db"

    with pytest.raises(LookupError):
        execute_dry_run(
            "REC-UNKNOWN",
            db_path=db_path,
        )


def test_unsupported_action_is_blocked(tmp_path):
    db_path = tmp_path / "approvals.db"

    create_approval(
        db_path,
        action_type="delete_system_files",
    )

    with pytest.raises(UnsupportedActionError):
        execute_dry_run(
            "REC-TEST-001",
            db_path=db_path,
        )


def test_duplicate_execution_returns_existing_result(tmp_path):
    db_path = tmp_path / "approvals.db"
    create_approval(db_path)

    first = execute_dry_run(
        "REC-TEST-001",
        db_path=db_path,
    )

    second = execute_dry_run(
        "REC-TEST-001",
        db_path=db_path,
    )

    assert first["execution_id"] == second["execution_id"]
    assert first["duplicate_request"] is False
    assert second["duplicate_request"] is True


def test_dry_run_does_not_change_system_or_network(tmp_path):
    db_path = tmp_path / "approvals.db"
    create_approval(db_path)

    result = execute_dry_run(
        "REC-TEST-001",
        db_path=db_path,
    )

    assert result["result"]["system_changed"] is False
    assert result["result"]["network_changed"] is False
    assert result["result"]["firewall_changed"] is False


def test_execution_result_persists_in_sqlite(tmp_path):
    db_path = tmp_path / "approvals.db"
    create_approval(db_path)

    execute_dry_run(
        "REC-TEST-001",
        db_path=db_path,
    )

    stored = get_execution(
        "REC-TEST-001",
        db_path=db_path,
    )

    assert stored is not None
    assert stored["execution_status"] == "dry_run_completed"
    assert stored["execution_mode"] == "dry_run"
    assert stored["result"]["simulated"] is True

    connection = sqlite3.connect(db_path)
    try:
        count = connection.execute(
            "SELECT COUNT(*) FROM response_executions"
        ).fetchone()[0]
    finally:
        connection.close()

    assert count == 1
