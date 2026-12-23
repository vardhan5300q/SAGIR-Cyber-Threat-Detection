
"""SAGIR Phase 3 - Multi-event threat correlation engine.

Uses observed Neo4j events to identify suspicious sequences.
This module is read-only and does not execute response actions.
"""

import ipaddress
import time
from datetime import datetime, timezone
from typing import Any, Optional

from backend.graph.neo4j_client import neo4j_client
from backend.models.correlation_schemas import (
    AttackChain,
    CorrelatedEvent,
    CorrelationFinding,
    CorrelationResponse,
)


AUTH_FAILURE_TYPES = {
    "authentication_failed",
    "login_failed",
    "failed_login",
    "auth_failure",
}

AUTH_SUCCESS_TYPES = {
    "authentication_success",
    "login_success",
    "successful_login",
    "auth_success",
}

SUSPICIOUS_ACCESS_TYPES = {
    "suspicious_resource_access",
    "unauthorized_access",
    "privilege_escalation",
    "sensitive_resource_access",
}

PORT_SCAN_TYPES = {
    "suricata_alert",
    "port_scan",
    "network_scan",
}

MAX_CORRELATION_WINDOW_SECONDS = 30 * 60


def _validate_ip(source_ip: str) -> str:
    """Validate and normalize an IPv4 or IPv6 address."""
    try:
        return str(ipaddress.ip_address(source_ip))
    except ValueError as exc:
        raise ValueError("A valid source IP address is required") from exc


def _parse_timestamp(value: Any) -> Optional[datetime]:
    """Parse an ISO timestamp without inventing missing timestamps."""
    if not isinstance(value, str) or not value.strip():
        return None

    try:
        parsed = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00")
        )

        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)

        return parsed.astimezone(timezone.utc)

    except (ValueError, OverflowError):
        return None


def _event_time(event: dict) -> Optional[datetime]:
    """Get the parsed event timestamp."""
    return _parse_timestamp(event.get("timestamp"))


def _event_type(event: dict) -> str:
    """Normalize event type for pattern matching."""
    return str(event.get("event_type") or "").strip().lower()


def _event_id(event: dict) -> str:
    """Return the stored event ID."""
    return str(event.get("id") or "")


def get_events_by_source_ip(
    source_ip: str,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Retrieve events logged from the specified IP.

    Only read-only parameterized Cypher is executed.
    """

    normalized_ip = _validate_ip(source_ip)

    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")

    query = """
    MATCH (l:LogEntry)-[:LOGGED_FROM]->(ip:IPAddress)
    WHERE ip.address = $source_ip
    RETURN properties(l) AS event
    ORDER BY l.timestamp ASC
    LIMIT $limit
    """

    records = neo4j_client.run_read_cypher(
        query,
        {
            "source_ip": normalized_ip,
            "limit": limit,
        },
    )

    events = []

    for record in records:
        event = record.get("event")

        if isinstance(event, dict):
            events.append(event)

    return events


def sort_events_by_timestamp(
    events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Sort valid timestamps chronologically.

    Events without valid timestamps are placed last and are not
    used for time-window-based conclusions.
    """

    return sorted(
        events,
        key=lambda event: (
            _event_time(event) is None,
            _event_time(event) or datetime.max.replace(
                tzinfo=timezone.utc
            ),
        ),
    )


def _within_correlation_window(
    first: dict,
    second: dict,
) -> bool:
    """Check whether two events have valid timestamps within 30 minutes."""

    first_time = _event_time(first)
    second_time = _event_time(second)

    if first_time is None or second_time is None:
        return False

    difference = (second_time - first_time).total_seconds()

    return 0 <= difference <= MAX_CORRELATION_WINDOW_SECONDS


def _make_finding(
    finding_type: str,
    title: str,
    description: str,
    events: list[dict],
    confidence: str = "medium",
) -> CorrelationFinding:

    return CorrelationFinding(
        finding_type=finding_type,
        title=title,
        description=description,
        event_ids=[
            _event_id(event)
            for event in events
            if _event_id(event)
        ],
        confidence=confidence,
    )


def detect_authentication_pattern(
    events: list[dict[str, Any]],
) -> list[CorrelationFinding]:
    """Detect repeated login failures followed by successful login."""

    findings = []

    ordered = sort_events_by_timestamp(events)

    failures = [
        event for event in ordered
        if _event_type(event) in AUTH_FAILURE_TYPES
        and _event_time(event) is not None
    ]

    successes = [
        event for event in ordered
        if _event_type(event) in AUTH_SUCCESS_TYPES
        and _event_time(event) is not None
    ]

    for success in successes:

        earlier_failures = [
            failure for failure in failures
            if _within_correlation_window(failure, success)
            and _event_time(failure) < _event_time(success)
        ]

        if len(earlier_failures) >= 2:

            matched = earlier_failures + [success]

            findings.append(
                _make_finding(
                    finding_type="authentication_anomaly",
                    title="Repeated login failures followed by success",
                    description=(
                        f"{len(earlier_failures)} authentication failures "
                        "were recorded before a successful login within "
                        "the configured 30-minute correlation window. "
                        "This is suspicious context, not proof of compromise."
                    ),
                    events=matched,
                    confidence="medium",
                )
            )

            # Avoid reporting the same sequence repeatedly.
            break

    return findings


def detect_suspicious_access_pattern(
    events: list[dict[str, Any]],
) -> list[CorrelationFinding]:
    """Identify suspicious access occurring after a successful login."""

    findings = []

    ordered = sort_events_by_timestamp(events)

    successes = [
        event for event in ordered
        if _event_type(event) in AUTH_SUCCESS_TYPES
        and _event_time(event) is not None
    ]

    accesses = [
        event for event in ordered
        if _event_type(event) in SUSPICIOUS_ACCESS_TYPES
        and _event_time(event) is not None
    ]

    for access in accesses:

        preceding_successes = [
            success for success in successes
            if _within_correlation_window(success, access)
            and _event_time(success) < _event_time(access)
        ]

        if preceding_successes:

            matched = [
                preceding_successes[-1],
                access,
            ]

            findings.append(
                _make_finding(
                    finding_type="suspicious_post_auth_access",
                    title="Suspicious access after successful authentication",
                    description=(
                        "A suspicious resource access event occurred "
                        "after successful authentication within the "
                        "30-minute correlation window."
                    ),
                    events=matched,
                    confidence="medium",
                )
            )

    return findings


def detect_port_scan_pattern(
    events: list[dict[str, Any]],
) -> list[CorrelationFinding]:
    """Identify recorded Suricata alerts with port-scan indicators."""

    findings = []

    for event in events:

        if _event_type(event) not in PORT_SCAN_TYPES:
            continue

        signature = str(event.get("signature") or "").lower()
        description = str(event.get("description") or "").lower()

        if "scan" not in signature and "scan" not in description:
            continue

        findings.append(
            _make_finding(
                finding_type="port_scan_observed",
                title="Network scan alert observed",
                description=(
                    "A recorded network security event contains a "
                    "scan indicator. The original alert should be "
                    "reviewed for confirmation."
                ),
                events=[event],
                confidence="medium",
            )
        )

    return findings


def calculate_risk_score(
    events: list[dict[str, Any]],
    findings: list[CorrelationFinding],
) -> tuple[int, str, str]:
    """Calculate an explainable heuristic correlation score.

    This is a demonstration score, not a calibrated probability.
    """

    score = 0
    reasons = []

    finding_weights = {
        "port_scan_observed": 15,
        "authentication_anomaly": 30,
        "suspicious_post_auth_access": 30,
    }

    for finding in findings:

        weight = finding_weights.get(
            finding.finding_type,
            0,
        )

        if weight:
            score += weight
            reasons.append(
                f"{finding.title}: +{weight}"
            )

    # Additional points for multiple distinct suspicious event types.
    suspicious_types = {
        _event_type(event)
        for event in events
        if _event_type(event) in (
            AUTH_FAILURE_TYPES
            | AUTH_SUCCESS_TYPES
            | SUSPICIOUS_ACCESS_TYPES
        )
    }

    if len(suspicious_types) >= 3:
        score += 10
        reasons.append("Multiple suspicious event categories: +10")

    score = min(score, 100)

    if score >= 70:
        level = "high"
    elif score >= 35:
        level = "medium"
    else:
        level = "low"

    explanation = (
        "; ".join(reasons)
        if reasons
        else "No configured suspicious sequence was identified."
    )

    return score, level, explanation


def _to_correlated_event(
    event: dict[str, Any],
) -> CorrelatedEvent:

    return CorrelatedEvent(
        event_id=_event_id(event) or "unknown",
        event_type=str(event.get("event_type") or "unknown"),
        timestamp=event.get("timestamp"),
        severity=str(event.get("severity") or "unknown"),
        source_ip=event.get("source_ip"),
        destination_ip=event.get("destination_ip"),
        description=str(event.get("description") or ""),
        trust_level=str(
            event.get("trust_level") or "observed_unverified"
        ),
    )


def correlate_source_ip(
    source_ip: str,
    limit: int = 200,
) -> CorrelationResponse:
    """Run multi-event correlation for a single source IP."""

    started = time.perf_counter()

    normalized_ip = _validate_ip(source_ip)

    events = get_events_by_source_ip(
        normalized_ip,
        limit=limit,
    )

    ordered_events = sort_events_by_timestamp(events)

    findings = []

    findings.extend(
        detect_port_scan_pattern(ordered_events)
    )

    findings.extend(
        detect_authentication_pattern(ordered_events)
    )

    findings.extend(
        detect_suspicious_access_pattern(ordered_events)
    )

    score, risk_level, explanation = calculate_risk_score(
        ordered_events,
        findings,
    )

    chains = []

    if findings:

        chains.append(
            AttackChain(
                chain_id=f"correlation-{normalized_ip}",
                source_ip=normalized_ip,
                events=[
                    _to_correlated_event(event)
                    for event in ordered_events
                ],
                findings=findings,
                risk_score=score,
                risk_level=risk_level,
                explanation=explanation,
            )
        )

    execution_time = round(
        (time.perf_counter() - started) * 1000,
        2,
    )

    return CorrelationResponse(
        status="success",
        source_ip=normalized_ip,
        total_events=len(ordered_events),
        attack_chain_detected=bool(findings),
        chains=chains,
        findings=findings,
        message=(
            "Potential suspicious event sequence identified. "
            "Manual investigation is required."
            if findings
            else "No configured suspicious sequence was identified."
        ),
        execution_time_ms=execution_time,
    )
