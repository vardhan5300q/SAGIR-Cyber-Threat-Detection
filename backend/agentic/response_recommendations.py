
"""SAGIR Phase 5.1 - Defensive Response Recommendation Engine.

Converts existing threat-correlation findings into defensive
recommendations. This module does not execute response actions.
"""

import hashlib
import json
from typing import Any

from backend.models.correlation_schemas import CorrelationResponse


# Only known finding types receive specialized recommendations.
# No recommendation automatically blocks or isolates anything.
RESPONSE_PLAYBOOKS = {
    "port_scan_observed": {
        "action_type": "review_network_activity",
        "title": "Review suspected network scanning",
        "description": (
            "Inspect the original network alert, review the targeted "
            "ports and destination systems, and check whether the "
            "activity is expected."
        ),
        "steps": [
            "Review the original network security alert.",
            "Identify the destination systems and targeted ports.",
            "Check whether the activity matches authorized scanning.",
            "Escalate for manual investigation if the activity is unexplained.",
        ],
    },
    "authentication_anomaly": {
        "action_type": "review_authentication_activity",
        "title": "Investigate unusual authentication activity",
        "description": (
            "Review repeated authentication failures followed by "
            "a successful login. Confirm whether the login was legitimate."
        ),
        "steps": [
            "Identify the account associated with the authentication events.",
            "Verify the successful login with the account owner.",
            "Review available login history and session activity.",
            "Consider credential protection measures if compromise is suspected.",
        ],
    },
    "suspicious_post_auth_access": {
        "action_type": "review_resource_access",
        "title": "Investigate suspicious resource access",
        "description": (
            "Review the resource accessed after successful authentication "
            "and determine whether the activity was authorized."
        ),
        "steps": [
            "Identify the resource involved in the suspicious access.",
            "Review the associated account and access permissions.",
            "Check related activity for additional suspicious behavior.",
            "Escalate to the security administrator if access was unauthorized.",
        ],
    },
}


def _recommendation_id(
    finding_type: str,
    event_ids: list[str],
) -> str:
    """Create a stable identifier for a recommendation."""

    canonical = json.dumps(
        {
            "finding_type": finding_type,
            "event_ids": sorted(set(event_ids)),
        },
        sort_keys=True,
        separators=(",", ":"),
    )

    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    return f"REC-{digest}"


def _get_priority(risk_level: str) -> str:
    """Map the existing heuristic risk level to review priority."""

    normalized = risk_level.strip().lower()

    if normalized == "high":
        return "high"

    if normalized == "medium":
        return "medium"

    return "low"


def generate_response_recommendations(
    correlation: CorrelationResponse,
) -> dict[str, Any]:
    """Generate defensive recommendations from correlation findings.

    This function:
    - Reuses existing Phase 3 correlation findings.
    - Includes supporting event IDs.
    - Produces stable recommendation identifiers.
    - Requires human review for every recommendation.
    - Never executes an action.
    """

    if not isinstance(correlation, CorrelationResponse):
        raise TypeError("correlation must be a CorrelationResponse")

    risk_score = 0
    risk_level = "low"

    if correlation.chains:
        highest_risk_chain = max(
            correlation.chains,
            key=lambda chain: chain.risk_score,
        )

        risk_score = highest_risk_chain.risk_score
        risk_level = highest_risk_chain.risk_level

    priority = _get_priority(risk_level)

    recommendations = []
    seen_ids = set()

    for finding in correlation.findings:

        finding_type = finding.finding_type

        playbook = RESPONSE_PLAYBOOKS.get(finding_type)

        if playbook is None:
            # Unknown findings receive only a generic investigation
            # recommendation. They never trigger a technical action.
            playbook = {
                "action_type": "manual_investigation",
                "title": "Manually investigate security finding",
                "description": (
                    "This finding has no specialized response playbook. "
                    "Review its evidence before deciding on further action."
                ),
                "steps": [
                    "Review the finding description and supporting events.",
                    "Validate the evidence using trusted security sources.",
                    "Escalate to the security administrator if necessary.",
                ],
            }

        event_ids = sorted(set(finding.event_ids))

        recommendation_id = _recommendation_id(
            finding_type,
            event_ids,
        )

        if recommendation_id in seen_ids:
            continue

        seen_ids.add(recommendation_id)

        recommendations.append({
            "recommendation_id": recommendation_id,
            "source_ip": correlation.source_ip,
            "finding_type": finding_type,
            "finding_title": finding.title,
            "finding_description": finding.description,
            "supporting_event_ids": event_ids,
            "action_type": playbook["action_type"],
            "title": playbook["title"],
            "description": playbook["description"],
            "steps": list(playbook["steps"]),
            "priority": priority,
            "risk_score": risk_score,
            "risk_level": risk_level,
            "finding_confidence": finding.confidence,
            "status": "pending_review",
            "requires_human_approval": True,
            "execution_mode": "recommendation_only",
        })

    return {
        "status": "success",
        "source_ip": correlation.source_ip,
        "total_recommendations": len(recommendations),
        "risk_score": risk_score,
        "risk_level": risk_level,
        "recommendations": recommendations,
        "limitations": [
            "Recommendations are based on heuristic correlation findings.",
            "A finding does not independently prove malicious activity.",
            "No firewall, account, or asset changes are performed.",
            "Every recommendation requires human review.",
        ],
        "message": (
            "Defensive recommendations generated for manual review."
            if recommendations
            else "No response recommendations are required."
        ),
    }
