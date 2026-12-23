
"""Unit tests for SAGIR Phase 3 threat correlation."""

from backend.agentic.threat_correlation import (
    sort_events_by_timestamp,
    detect_authentication_pattern,
    detect_suspicious_access_pattern,
    detect_port_scan_pattern,
    calculate_risk_score,
    correlate_source_ip,
)


def sample_events():
    return [
        {
            "id": "event-1",
            "event_type": "suricata_alert",
            "timestamp": "2026-12-22T14:30:00+00:00",
            "severity": "medium",
            "source_ip": "192.168.1.100",
            "signature": "ET SCAN Potential TCP Port Scan",
            "description": "Network port scan detected",
            "trust_level": "observed_unverified",
        },
        {
            "id": "event-2",
            "event_type": "authentication_failed",
            "timestamp": "2026-12-22T14:31:00+00:00",
            "severity": "medium",
            "source_ip": "192.168.1.100",
            "description": "TEST DATA: Failed login",
        },
        {
            "id": "event-3",
            "event_type": "authentication_failed",
            "timestamp": "2026-12-22T14:32:00+00:00",
            "severity": "medium",
            "source_ip": "192.168.1.100",
            "description": "TEST DATA: Second failed login",
        },
        {
            "id": "event-4",
            "event_type": "authentication_success",
            "timestamp": "2026-12-22T14:33:00+00:00",
            "severity": "high",
            "source_ip": "192.168.1.100",
            "description": "TEST DATA: Successful login",
        },
        {
            "id": "event-5",
            "event_type": "suspicious_resource_access",
            "timestamp": "2026-12-22T14:34:00+00:00",
            "severity": "high",
            "source_ip": "192.168.1.100",
            "description": "TEST DATA: Suspicious resource access",
        },
    ]


def test_events_are_sorted_chronologically():
    events = sample_events()[::-1]

    result = sort_events_by_timestamp(events)

    assert result[0]["id"] == "event-1"
    assert result[-1]["id"] == "event-5"


def test_repeated_authentication_failures_followed_by_success():
    findings = detect_authentication_pattern(sample_events())

    assert len(findings) == 1
    assert findings[0].finding_type == "authentication_anomaly"
    assert set(findings[0].event_ids) == {
        "event-2", "event-3", "event-4"
    }


def test_suspicious_access_after_successful_login():
    findings = detect_suspicious_access_pattern(sample_events())

    assert len(findings) == 1
    assert findings[0].finding_type == "suspicious_post_auth_access"


def test_port_scan_detection():
    findings = detect_port_scan_pattern(sample_events())

    assert len(findings) == 1
    assert findings[0].finding_type == "port_scan_observed"


def test_risk_score_is_explainable_and_bounded():
    events = sample_events()

    findings = (
        detect_port_scan_pattern(events)
        + detect_authentication_pattern(events)
        + detect_suspicious_access_pattern(events)
    )

    score, level, explanation = calculate_risk_score(
        events, findings
    )

    assert 0 <= score <= 100
    assert level == "high"
    assert "Network scan alert observed" in explanation
    assert "Repeated login failures followed by success" in explanation


def test_no_events_produces_no_attack_chain(monkeypatch):
    monkeypatch.setattr(
        "backend.agentic.threat_correlation.get_events_by_source_ip",
        lambda *_args, **_kwargs: [],
    )

    result = correlate_source_ip("192.168.1.200")

    assert result.total_events == 0
    assert result.attack_chain_detected is False
    assert result.chains == []


def test_invalid_ip_is_rejected():
    import pytest

    with pytest.raises(ValueError):
        correlate_source_ip("999.999.999.999")
