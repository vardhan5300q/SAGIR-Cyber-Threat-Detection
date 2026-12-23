
"""SAGIR Phase 5.5.1 - Response execution verification.

Verifies persisted execution records.
Does not claim that a real-world threat was mitigated.
"""

from typing import Any

from backend.agentic.response_executor import get_execution


def verify_response_execution(
    recommendation_id: str,
) -> dict[str, Any]:
    """Verify the saved execution record for a recommendation."""

    if not isinstance(recommendation_id, str) or not recommendation_id.strip():
        raise ValueError("recommendation_id is required")

    recommendation_id = recommendation_id.strip()

    execution = get_execution(recommendation_id)

    if execution is None:
        return {
            "status": "success",
            "recommendation_id": recommendation_id,
            "execution_found": False,
            "execution_verified": False,
            "simulation_only": None,
            "real_world_mitigation_verified": False,
            "verification_status": "execution_not_found",
            "message": "No saved execution record was found.",
        }

    execution_id = execution.get("execution_id")
    execution_status = execution.get("execution_status")
    execution_mode = execution.get("execution_mode")
    action_type = execution.get("action_type")
    result = execution.get("result")

    # Validate the persisted execution record.
    if not isinstance(result, dict):
        return {
            "status": "success",
            "recommendation_id": recommendation_id,
            "execution_id": execution_id,
            "execution_found": True,
            "execution_verified": False,
            "simulation_only": None,
            "real_world_mitigation_verified": False,
            "verification_status": "invalid_execution_record",
            "message": "The execution result has an invalid structure.",
        }

    if execution_status != "dry_run_completed":
        return {
            "status": "success",
            "recommendation_id": recommendation_id,
            "execution_id": execution_id,
            "execution_found": True,
            "execution_status": execution_status,
            "execution_verified": False,
            "simulation_only": execution_mode == "dry_run",
            "real_world_mitigation_verified": False,
            "verification_status": "execution_failed",
            "message": "The saved execution is not marked as successfully completed.",
        }

    expected_flags = {
        "simulated": True,
        "system_changed": False,
        "network_changed": False,
        "firewall_changed": False,
    }

    flags_match = all(
        result.get(key) is expected
        for key, expected in expected_flags.items()
    )

    action_matches = result.get("action_type") == action_type
    recommendation_matches = (
        result.get("recommendation_id") == recommendation_id
    )

    verified = (
        execution_mode == "dry_run"
        and flags_match
        and action_matches
        and recommendation_matches
        and bool(execution_id)
    )

    if not verified:
        return {
            "status": "success",
            "recommendation_id": recommendation_id,
            "execution_id": execution_id,
            "execution_found": True,
            "execution_status": execution_status,
            "execution_verified": False,
            "simulation_only": execution_mode == "dry_run",
            "real_world_mitigation_verified": False,
            "verification_status": "verification_failed",
            "message": "The saved execution record did not pass verification checks.",
        }

    return {
        "status": "success",
        "recommendation_id": recommendation_id,
        "execution_id": execution_id,
        "execution_status": execution_status,
        "execution_mode": execution_mode,
        "action_type": action_type,
        "execution_found": True,
        "execution_verified": True,
        "simulation_only": True,
        "real_world_mitigation_verified": False,
        "verification_status": "simulation_verified",
        "message": (
            "Dry-run execution record verified. "
            "Real-world mitigation has not been established."
        ),
    }
