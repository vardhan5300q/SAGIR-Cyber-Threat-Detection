
import pytest

from backend.agentic.incident_store import (
    create_incident,
    get_incident,
    list_incidents,
    update_incident_status,
    add_incident_note,
    link_recommendation,
    link_execution,
)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test_incidents.db"


def test_create_incident(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Suspicious authentication activity",
        created_by="security_admin",
        db_path=db_path,
    )

    assert incident["incident_id"].startswith("INC-")
    assert incident["source_ip"] == "192.168.1.100"
    assert incident["status"] == "open"
    assert incident["created_by"] == "security_admin"
    assert incident["recommendation_ids"] == []
    assert incident["execution_ids"] == []
    assert len(incident["history"]) == 1


def test_create_incident_with_multiple_links(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Multiple suspicious findings",
        created_by="admin",
        recommendation_ids=["REC-001", "REC-002"],
        execution_ids=["EXEC-001", "EXEC-002"],
        db_path=db_path,
    )

    assert len(incident["recommendation_ids"]) == 2
    assert len(incident["execution_ids"]) == 2


def test_get_unknown_incident(db_path):
    assert get_incident("INC-UNKNOWN", db_path) is None


def test_list_incidents(db_path):
    create_incident(
        source_ip="192.168.1.100",
        description="First incident",
        created_by="admin",
        db_path=db_path,
    )

    create_incident(
        source_ip="192.168.1.200",
        description="Second incident",
        created_by="admin",
        db_path=db_path,
    )

    incidents = list_incidents(db_path=db_path)

    assert len(incidents) == 2


def test_filter_incidents_by_status(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Test incident",
        created_by="admin",
        db_path=db_path,
    )

    update_incident_status(
        incident_id=incident["incident_id"],
        status="under_investigation",
        actor="reviewer",
        db_path=db_path,
    )

    results = list_incidents(
        status="under_investigation",
        db_path=db_path,
    )

    assert len(results) == 1


def test_update_incident_status(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Authentication anomaly",
        created_by="admin",
        db_path=db_path,
    )

    updated = update_incident_status(
        incident_id=incident["incident_id"],
        status="resolved",
        actor="security_admin",
        verification_status="simulation_verified",
        resolution_details="Reviewed and closed for demonstration.",
        db_path=db_path,
    )

    assert updated["status"] == "resolved"
    assert updated["verification_status"] == "simulation_verified"
    assert updated["resolution_details"] == (
        "Reviewed and closed for demonstration."
    )
    assert len(updated["history"]) == 2


def test_add_investigation_note(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Suspicious access",
        created_by="admin",
        db_path=db_path,
    )

    updated = add_incident_note(
        incident_id=incident["incident_id"],
        note="Investigated the related authentication events.",
        actor="analyst",
        db_path=db_path,
    )

    assert len(updated["history"]) == 2
    assert updated["history"][-1]["event_type"] == (
        "investigation_note_added"
    )


def test_link_recommendation(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Test incident",
        created_by="admin",
        db_path=db_path,
    )

    updated = link_recommendation(
        incident_id=incident["incident_id"],
        recommendation_id="REC-001",
        db_path=db_path,
    )

    assert "REC-001" in updated["recommendation_ids"]


def test_link_execution(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Test incident",
        created_by="admin",
        db_path=db_path,
    )

    updated = link_execution(
        incident_id=incident["incident_id"],
        execution_id="EXEC-001",
        db_path=db_path,
    )

    assert "EXEC-001" in updated["execution_ids"]


def test_duplicate_links_are_not_created(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Test incident",
        created_by="admin",
        db_path=db_path,
    )

    incident_id = incident["incident_id"]

    link_recommendation(
        incident_id,
        "REC-001",
        db_path=db_path,
    )

    updated = link_recommendation(
        incident_id,
        "REC-001",
        db_path=db_path,
    )

    assert updated["recommendation_ids"].count("REC-001") == 1


def test_invalid_ip_rejected(db_path):
    with pytest.raises(ValueError):
        create_incident(
            source_ip="invalid-ip",
            description="Test incident",
            created_by="admin",
            db_path=db_path,
        )


def test_invalid_status_rejected(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Test incident",
        created_by="admin",
        db_path=db_path,
    )

    with pytest.raises(ValueError):
        update_incident_status(
            incident_id=incident["incident_id"],
            status="invalid_status",
            actor="admin",
            db_path=db_path,
        )


def test_unknown_incident_update_rejected(db_path):
    with pytest.raises(LookupError):
        update_incident_status(
            incident_id="INC-UNKNOWN",
            status="resolved",
            actor="admin",
            db_path=db_path,
        )


def test_database_persistence(db_path):
    incident = create_incident(
        source_ip="192.168.1.100",
        description="Persistence test",
        created_by="admin",
        db_path=db_path,
    )

    retrieved = get_incident(
        incident["incident_id"],
        db_path,
    )

    assert retrieved is not None
    assert retrieved["incident_id"] == incident["incident_id"]
