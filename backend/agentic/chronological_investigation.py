
"""SAGIR Phase 4.2 - Chronological Graph Correlation.

Combines Phase 3 event-pattern detection with Phase 4 graph investigation.
Read-only: this module does not execute response actions.
"""

import time
from typing import Any

from backend.agentic.threat_correlation import (
    get_events_by_source_ip,
    sort_events_by_timestamp,
    detect_port_scan_pattern,
    detect_authentication_pattern,
    detect_suspicious_access_pattern,
    calculate_risk_score,
)
from backend.agentic.graph_investigation import investigate_source_ip


def _as_dict(value: Any) -> dict:
    """Convert Pydantic models or dictionaries into dictionaries."""
    if isinstance(value, dict):
        return value

    if hasattr(value, "model_dump"):
        return value.model_dump()

    if hasattr(value, "dict"):
        return value.dict()

    return {}


def _serialize_findings(findings: list) -> list[dict]:
    return [_as_dict(item) for item in findings]


def _serialize_entities(entities: list) -> list[dict]:
    return [_as_dict(item) for item in entities]


def investigate_chronologically(
    source_ip: str,
    limit: int = 200,
    depth: int = 3,
    max_paths: int = 50,
) -> dict:
    """Combine chronological event correlation and graph investigation."""

    started = time.perf_counter()

    # -------------------------------------------------
    # STEP 1: Retrieve and sort source IP events.
    # -------------------------------------------------

    events = get_events_by_source_ip(
        source_ip=source_ip,
        limit=limit,
    )

    ordered_events = sort_events_by_timestamp(events)

    # -------------------------------------------------
    # STEP 2: Reuse Phase 3 detection functions.
    # -------------------------------------------------

    findings = []

    findings.extend(detect_port_scan_pattern(ordered_events))
    findings.extend(detect_authentication_pattern(ordered_events))
    findings.extend(detect_suspicious_access_pattern(ordered_events))

    risk_score, risk_level, risk_explanation = calculate_risk_score(
        ordered_events,
        findings,
    )

    # -------------------------------------------------
    # STEP 3: Create a chronological event timeline.
    # -------------------------------------------------

    timeline = []

    for index, event in enumerate(ordered_events, start=1):
        timeline.append({
            "sequence": index,
            "event_id": str(event.get("id") or "unknown"),
            "event_type": str(event.get("event_type") or "unknown"),
            "timestamp": event.get("timestamp"),
            "severity": str(event.get("severity") or "unknown"),
            "source_ip": event.get("source_ip"),
            "destination_ip": event.get("destination_ip"),
            "description": str(event.get("description") or ""),
            "trust_level": str(
                event.get("trust_level") or "observed_unverified"
            ),
        })

    # -------------------------------------------------
    # STEP 4: Retrieve Phase 4 graph investigation.
    # -------------------------------------------------

    graph_result = investigate_source_ip(
        source_ip=source_ip,
        depth=depth,
        max_paths=max_paths,
    )

    graph_data = _as_dict(graph_result)

    # -------------------------------------------------
    # STEP 5: Connect findings to graph event evidence.
    # -------------------------------------------------

    finding_data = _serialize_findings(findings)

    timeline_ids = {
        item["event_id"]
        for item in timeline
        if item["event_id"] != "unknown"
    }

    for finding in finding_data:
        finding["timeline_event_ids"] = [
            event_id
            for event_id in finding.get("event_ids", [])
            if event_id in timeline_ids
        ]

    attack_paths = graph_data.get("attack_paths", [])

    # Normalize graph path objects.
    attack_paths = [
        _as_dict(path)
        for path in attack_paths
    ]

    # Identify graph paths supported by the retrieved timeline.
    for path in attack_paths:
        supporting_ids = path.get("supporting_event_ids", [])

        path["timeline_event_ids"] = [
            event_id
            for event_id in supporting_ids
            if event_id in timeline_ids
        ]

    # -------------------------------------------------
    # STEP 6: Return the combined investigation report.
    # -------------------------------------------------

    execution_time = round(
        (time.perf_counter() - started) * 1000,
        2,
    )

    return {
        "status": "success",
        "source_ip": source_ip,
        "summary": {
            "total_events": len(ordered_events),
            "total_findings": len(finding_data),
            "attack_chain_detected": bool(finding_data),
            "risk_score": risk_score,
            "risk_level": risk_level,
            "risk_explanation": risk_explanation,
            "total_graph_nodes": graph_data.get("total_nodes", 0),
            "total_graph_relationships": graph_data.get(
                "total_relationships", 0
            ),
            "total_attack_paths": len(attack_paths),
        },
        "timeline": timeline,
        "findings": finding_data,
        "graph": {
            "investigation_depth": graph_data.get(
                "investigation_depth", depth
            ),
            "related_assets": _serialize_entities(
                graph_data.get("related_assets", [])
            ),
            "related_vulnerabilities": _serialize_entities(
                graph_data.get("related_vulnerabilities", [])
            ),
            "related_threat_actors": _serialize_entities(
                graph_data.get("related_threat_actors", [])
            ),
            "attack_paths": attack_paths,
            "findings": graph_data.get("findings", []),
        },
        "limitations": [
            "Risk score is a heuristic score, not a probability.",
            "Graph relationships do not independently prove an attack.",
            "Events without valid timestamps cannot support chronological conclusions.",
            "Observed event data is not independently verified.",
        ],
        "execution_time_ms": execution_time,
        "message": (
            "Potential suspicious activity identified. "
            "Manual investigation is required."
            if finding_data
            else "No configured suspicious event sequence was identified."
        ),
    }
