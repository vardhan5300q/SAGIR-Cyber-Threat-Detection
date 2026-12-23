
import pytest

from backend.agentic.approval_store import (
    submit_recommendation,
    get_approval,
    list_approvals,
    decide_approval,
)


def make_recommendation(recommendation_id="REC-test-001"):
    return {
        "recommendation_id": recommendation_id,
        "source_ip": "192.168.1.100",
        "finding_type": "authentication_anomaly",
        "title": "Investigate unusual authentication activity",
        "supporting_event_ids": ["event-1", "event-2"],
        "requires_human_approval": True,
        "execution_mode": "recommendation_only",
    }


def test_submit_creates_pending_approval(tmp_path):
    db = tmp_path / "approvals.db"

    result = submit_recommendation(
        make_recommendation(),
        submitted_by="operator-1",
        db_path=db,
    )

    assert result["status"] == "pending"
    assert result["submitted_by"] == "operator-1"
    assert result["recommendation_id"] == "REC-test-001"


def test_duplicate_submission_does_not_create_duplicate(tmp_path):
    db = tmp_path / "approvals.db"
    recommendation = make_recommendation()

    first = submit_recommendation(
        recommendation, "operator-1", db
    )
    second = submit_recommendation(
        recommendation, "operator-2", db
    )

    assert first["recommendation_id"] == second["recommendation_id"]
    assert len(list_approvals(db_path=db)) == 1
    assert second["submitted_by"] == "operator-1"


def test_get_approval_returns_saved_record(tmp_path):
    db = tmp_path / "approvals.db"

    submit_recommendation(make_recommendation(), "operator-1", db)

    result = get_approval("REC-test-001", db)

    assert result is not None
    assert result["recommendation"]["finding_type"] == (
        "authentication_anomaly"
    )


def test_approve_pending_recommendation(tmp_path):
    db = tmp_path / "approvals.db"

    submit_recommendation(make_recommendation(), "operator-1", db)

    result = decide_approval(
        recommendation_id="REC-test-001",
        decision="approved",
        reviewer_id="reviewer-1",
        reason="Reviewed the supporting evidence.",
        db_path=db,
    )

    assert result["status"] == "approved"
    assert result["reviewer_id"] == "reviewer-1"
    assert result["decided_at"] is not None


def test_reject_requires_reason(tmp_path):
    db = tmp_path / "approvals.db"

    submit_recommendation(make_recommendation(), "operator-1", db)

    with pytest.raises(ValueError, match="reason is required"):
        decide_approval(
            "REC-test-001",
            "rejected",
            "reviewer-1",
            db_path=db,
        )


def test_reject_pending_recommendation(tmp_path):
    db = tmp_path / "approvals.db"

    submit_recommendation(make_recommendation(), "operator-1", db)

    result = decide_approval(
        "REC-test-001",
        "rejected",
        "reviewer-1",
        "Insufficient evidence.",
        db,
    )

    assert result["status"] == "rejected"
    assert result["decision_reason"] == "Insufficient evidence."


def test_cannot_change_completed_decision(tmp_path):
    db = tmp_path / "approvals.db"

    submit_recommendation(make_recommendation(), "operator-1", db)

    decide_approval(
        "REC-test-001",
        "approved",
        "reviewer-1",
        db_path=db,
    )

    with pytest.raises(ValueError, match="cannot be changed"):
        decide_approval(
            "REC-test-001",
            "rejected",
            "reviewer-2",
            "Changed my mind.",
            db,
        )


def test_unknown_recommendation_cannot_be_decided(tmp_path):
    db = tmp_path / "approvals.db"

    with pytest.raises(LookupError, match="not found"):
        decide_approval(
            "REC-does-not-exist",
            "approved",
            "reviewer-1",
            db_path=db,
        )


def test_invalid_decision_is_rejected(tmp_path):
    db = tmp_path / "approvals.db"

    with pytest.raises(ValueError, match="approved or rejected"):
        decide_approval(
            "REC-test-001",
            "executed",
            "reviewer-1",
            db_path=db,
        )


def test_list_approvals_by_status(tmp_path):
    db = tmp_path / "approvals.db"

    submit_recommendation(make_recommendation(), "operator-1", db)

    pending = list_approvals(status="pending", db_path=db)
    approved = list_approvals(status="approved", db_path=db)

    assert len(pending) == 1
    assert len(approved) == 0


def test_recommendation_without_human_approval_is_rejected(tmp_path):
    recommendation = make_recommendation()
    recommendation["requires_human_approval"] = False

    with pytest.raises(ValueError, match="must require human approval"):
        submit_recommendation(
            recommendation,
            "operator-1",
            tmp_path / "approvals.db",
        )

