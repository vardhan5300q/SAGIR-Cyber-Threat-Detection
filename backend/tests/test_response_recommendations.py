
from backend.agentic.response_recommendations import (
    generate_response_recommendations,
)
from backend.models.correlation_schemas import (
    CorrelationResponse,
    AttackChain,
    CorrelationFinding,
)


def make_correlation(
    findings=None,
    risk_score=85,
    risk_level="high",
):
    findings = findings or []

    chain = AttackChain(
        chain_id="test-chain",
        source_ip="192.168.1.100",
        findings=findings,
        risk_score=risk_score,
        risk_level=risk_level,
        explanation="Synthetic test scenario.",
    )

    return CorrelationResponse(
        source_ip="192.168.1.100",
        total_events=5,
        attack_chain_detected=bool(findings),
        chains=[chain] if findings else [],
        findings=findings,
    )


def test_authentication_anomaly_generates_recommendation():
    finding = CorrelationFinding(
        finding_type="authentication_anomaly",
        title="Repeated login failures followed by success",
        description="Synthetic authentication anomaly.",
        event_ids=["event-1", "event-2", "event-3"],
        confidence="medium",
    )

    result = generate_response_recommendations(
        make_correlation([finding])
    )

    assert result["total_recommendations"] == 1

    recommendation = result["recommendations"][0]

    assert recommendation["action_type"] == (
        "review_authentication_activity"
    )
    assert recommendation["requires_human_approval"] is True
    assert recommendation["status"] == "pending_review"
    assert recommendation["execution_mode"] == "recommendation_only"


def test_port_scan_generates_network_review_recommendation():
    finding = CorrelationFinding(
        finding_type="port_scan_observed",
        title="Network scan alert observed",
        description="Synthetic network scan indicator.",
        event_ids=["event-1"],
    )

    result = generate_response_recommendations(
        make_correlation([finding])
    )

    recommendation = result["recommendations"][0]

    assert recommendation["action_type"] == "review_network_activity"
    assert recommendation["priority"] == "high"


def test_suspicious_access_generates_resource_review():
    finding = CorrelationFinding(
        finding_type="suspicious_post_auth_access",
        title="Suspicious access after authentication",
        description="Synthetic suspicious access.",
        event_ids=["event-4", "event-5"],
    )

    result = generate_response_recommendations(
        make_correlation([finding], risk_score=50, risk_level="medium")
    )

    recommendation = result["recommendations"][0]

    assert recommendation["action_type"] == "review_resource_access"
    assert recommendation["priority"] == "medium"


def test_unknown_finding_gets_manual_review_only():
    finding = CorrelationFinding(
        finding_type="unknown_finding",
        title="Unknown security finding",
        description="Test unknown finding.",
        event_ids=["event-1"],
    )

    result = generate_response_recommendations(
        make_correlation([finding])
    )

    recommendation = result["recommendations"][0]

    assert recommendation["action_type"] == "manual_investigation"
    assert recommendation["requires_human_approval"] is True
    assert recommendation["execution_mode"] == "recommendation_only"


def test_no_findings_returns_empty_recommendations():
    result = generate_response_recommendations(
        make_correlation([])
    )

    assert result["status"] == "success"
    assert result["total_recommendations"] == 0
    assert result["recommendations"] == []


def test_recommendation_ids_are_stable():
    finding = CorrelationFinding(
        finding_type="authentication_anomaly",
        title="Authentication anomaly",
        description="Test finding.",
        event_ids=["event-2", "event-1"],
    )

    first = generate_response_recommendations(
        make_correlation([finding])
    )

    second = generate_response_recommendations(
        make_correlation([finding])
    )

    first_id = first["recommendations"][0]["recommendation_id"]
    second_id = second["recommendations"][0]["recommendation_id"]

    assert first_id == second_id


def test_duplicate_findings_are_not_repeated():
    finding = CorrelationFinding(
        finding_type="port_scan_observed",
        title="Network scan alert observed",
        description="Test finding.",
        event_ids=["event-1"],
    )

    result = generate_response_recommendations(
        make_correlation([finding, finding])
    )

    assert result["total_recommendations"] == 1


def test_recommendation_does_not_execute_actions():
    finding = CorrelationFinding(
        finding_type="port_scan_observed",
        title="Network scan alert observed",
        description="Test finding.",
        event_ids=["event-1"],
    )

    result = generate_response_recommendations(
        make_correlation([finding])
    )

    recommendation = result["recommendations"][0]

    assert recommendation["execution_mode"] == "recommendation_only"
    assert recommendation["requires_human_approval"] is True
    assert "firewall_block" not in recommendation["action_type"]
