
import pytest

from backend.agentic.audit_store import (
    initialize_audit_db,
    record_audit_event,
    list_audit_events,
    get_audit_event,
)


def test_initialize_audit_db(tmp_path):
    db_path = tmp_path / "audit.db"

    initialize_audit_db(db_path)

    events = list_audit_events(db_path=db_path)

    assert events == []


def test_record_audit_event(tmp_path):
    db_path = tmp_path / "audit.db"

    event = record_audit_event(
        event_type="approval_submitted",
        recommendation_id="REC-TEST-001",
        actor="admin",
        source_ip="192.168.1.100",
        details={"status": "pending"},
        db_path=db_path,
    )

    assert event["audit_id"].startswith("AUDIT-")
    assert event["event_type"] == "approval_submitted"
    assert event["recommendation_id"] == "REC-TEST-001"
    assert event["actor"] == "admin"


def test_get_audit_event(tmp_path):
    db_path = tmp_path / "audit.db"

    created = record_audit_event(
        event_type="execution_completed",
        recommendation_id="REC-TEST-002",
        execution_id="EXEC-TEST-001",
        details={"simulated": True},
        db_path=db_path,
    )

    retrieved = get_audit_event(
        created["audit_id"],
        db_path=db_path,
    )

    assert retrieved is not None
    assert retrieved["audit_id"] == created["audit_id"]
    assert retrieved["execution_id"] == "EXEC-TEST-001"


def test_filter_by_recommendation_id(tmp_path):
    db_path = tmp_path / "audit.db"

    record_audit_event(
        event_type="approval_submitted",
        recommendation_id="REC-A",
        db_path=db_path,
    )

    record_audit_event(
        event_type="execution_completed",
        recommendation_id="REC-B",
        db_path=db_path,
    )

    events = list_audit_events(
        recommendation_id="REC-A",
        db_path=db_path,
    )

    assert len(events) == 1
    assert events[0]["recommendation_id"] == "REC-A"


def test_filter_by_event_type(tmp_path):
    db_path = tmp_path / "audit.db"

    record_audit_event(
        event_type="approval_submitted",
        recommendation_id="REC-A",
        db_path=db_path,
    )

    record_audit_event(
        event_type="execution_completed",
        recommendation_id="REC-A",
        db_path=db_path,
    )

    events = list_audit_events(
        event_type="execution_completed",
        db_path=db_path,
    )

    assert len(events) == 1
    assert events[0]["event_type"] == "execution_completed"


def test_invalid_event_type_rejected(tmp_path):
    db_path = tmp_path / "audit.db"

    with pytest.raises(ValueError):
        record_audit_event(
            event_type="invalid_event",
            db_path=db_path,
        )


def test_invalid_limit_rejected(tmp_path):
    db_path = tmp_path / "audit.db"

    with pytest.raises(ValueError):
        list_audit_events(
            limit=1000,
            db_path=db_path,
        )


def test_non_dictionary_details_rejected(tmp_path):
    db_path = tmp_path / "audit.db"

    with pytest.raises(ValueError):
        record_audit_event(
            event_type="approval_submitted",
            details="not a dictionary",
            db_path=db_path,
        )


def test_non_serializable_details_rejected(tmp_path):
    db_path = tmp_path / "audit.db"

    with pytest.raises(ValueError):
        record_audit_event(
            event_type="approval_submitted",
            details={"invalid": object()},
            db_path=db_path,
        )


def test_large_details_rejected(tmp_path):
    db_path = tmp_path / "audit.db"

    with pytest.raises(ValueError):
        record_audit_event(
            event_type="approval_submitted",
            details={"data": "x" * 17000},
            db_path=db_path,
        )


def test_audit_events_are_persisted(tmp_path):
    db_path = tmp_path / "audit.db"

    created = record_audit_event(
        event_type="recommendation_generated",
        recommendation_id="REC-PERSIST-001",
        db_path=db_path,
    )

    events = list_audit_events(db_path=db_path)

    assert len(events) == 1
    assert events[0]["audit_id"] == created["audit_id"]


def test_unknown_audit_id_returns_none(tmp_path):
    db_path = tmp_path / "audit.db"

    result = get_audit_event(
        "AUDIT-DOES-NOT-EXIST",
        db_path=db_path,
    )

    assert result is None
