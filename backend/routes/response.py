
"""SAGIR Phase 5 - Response recommendations, approvals,
controlled execution, audit logging and verification.
"""

from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.agentic.threat_correlation import correlate_source_ip

from backend.agentic.response_recommendations import (
    generate_response_recommendations,
)

from backend.agentic.approval_store import (
    submit_recommendation,
    get_approval,
    list_approvals,
    decide_approval,
)

from backend.agentic.response_executor import (
    execute_dry_run,
    get_execution,
    ApprovalRequiredError,
    UnsupportedActionError,
)

from backend.agentic.audit_store import (
    list_audit_events,
    get_audit_event,
)

from backend.agentic.response_verification import (
    verify_response_execution,
)


router = APIRouter()


# ---------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------

class ApprovalSubmission(BaseModel):
    source_ip: str
    recommendation_id: str = Field(min_length=1)
    submitted_by: str = Field(min_length=1, max_length=100)


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer_id: str = Field(min_length=1, max_length=100)
    reason: Optional[str] = Field(default="", max_length=1000)


# ---------------------------------------------------------
# Phase 5.1 - Response Recommendations
# ---------------------------------------------------------

@router.get("/api/response/recommendations/{source_ip}")
async def get_response_recommendations(
    source_ip: str,
    limit: int = Query(default=200, ge=1, le=500),
):
    """Generate defensive recommendations for a source IP."""

    try:
        correlation = correlate_source_ip(
            source_ip=source_ip,
            limit=limit,
        )

        return generate_response_recommendations(correlation)

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Response recommendation service is unavailable.",
        )


# ---------------------------------------------------------
# Phase 5.2 - Submit Recommendation for Human Approval
# ---------------------------------------------------------

@router.post("/api/response/approvals")
async def create_approval(payload: ApprovalSubmission):
    """Submit a server-generated recommendation for review."""

    try:
        correlation = correlate_source_ip(
            source_ip=payload.source_ip,
            limit=200,
        )

        result = generate_response_recommendations(correlation)

        recommendation = next(
            (
                item
                for item in result.get("recommendations", [])
                if item.get("recommendation_id") == payload.recommendation_id
            ),
            None,
        )

        if recommendation is None:
            raise HTTPException(
                status_code=404,
                detail="Recommendation not found for this source IP.",
            )

        return submit_recommendation(
            recommendation=recommendation,
            submitted_by=payload.submitted_by,
        )

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to submit approval request.",
        )


# ---------------------------------------------------------
# Phase 5.2 - List Approval Records
# ---------------------------------------------------------

@router.get("/api/response/approvals")
async def get_approvals(
    status: Optional[Literal["pending", "approved", "rejected"]] = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    """List approval records, optionally filtered by status."""

    try:
        records = list_approvals(
            status=status,
            limit=limit,
        )

        return {
            "status": "success",
            "total": len(records),
            "approvals": records,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve approval records.",
        )


# ---------------------------------------------------------
# Phase 5.2 - Get Individual Approval
# ---------------------------------------------------------

@router.get("/api/response/approvals/{recommendation_id}")
async def get_approval_record(recommendation_id: str):
    """Retrieve one approval record."""

    try:
        record = get_approval(recommendation_id)

        if record is None:
            raise HTTPException(
                status_code=404,
                detail="Approval record not found.",
            )

        return record

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve approval record.",
        )


# ---------------------------------------------------------
# Phase 5.2 - Human Approval Decision
# ---------------------------------------------------------

@router.post(
    "/api/response/approvals/{recommendation_id}/decision"
)
async def make_approval_decision(
    recommendation_id: str,
    payload: ApprovalDecision,
):
    """Approve or reject a pending recommendation."""

    try:
        return decide_approval(
            recommendation_id=recommendation_id,
            decision=payload.decision,
            reviewer_id=payload.reviewer_id,
            reason=payload.reason or "",
        )

    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="Approval record not found.",
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to record approval decision.",
        )


# ---------------------------------------------------------
# Phase 5.3 - Controlled Dry-Run Execution
# ---------------------------------------------------------

@router.post(
    "/api/response/execute/{recommendation_id}"
)
async def execute_response_dry_run(recommendation_id: str):
    """Execute an approved recommendation in dry-run mode only."""

    try:
        return execute_dry_run(recommendation_id)

    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="Approval record not found.",
        )

    except ApprovalRequiredError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc),
        )

    except UnsupportedActionError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Dry-run execution service is unavailable.",
        )


# ---------------------------------------------------------
# Phase 5.3 - Retrieve Execution Result
# ---------------------------------------------------------

@router.get(
    "/api/response/executions/{recommendation_id}"
)
async def get_response_execution(recommendation_id: str):
    """Retrieve the saved dry-run execution result."""

    try:
        result = get_execution(recommendation_id)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Execution record not found.",
            )

        return result

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve execution record.",
        )


# ---------------------------------------------------------
# Phase 5.4 - List Response Audit Events
# ---------------------------------------------------------

@router.get("/api/response/audit")
async def get_response_audit(
    recommendation_id: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    """Retrieve response audit events with optional filters."""

    try:
        events = list_audit_events(
            recommendation_id=recommendation_id,
            event_type=event_type,
            limit=limit,
        )

        return {
            "status": "success",
            "total": len(events),
            "audit_events": events,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve response audit events.",
        )


# ---------------------------------------------------------
# Phase 5.4 - Retrieve Individual Audit Event
# ---------------------------------------------------------

@router.get("/api/response/audit/{audit_id}")
async def get_response_audit_event(audit_id: str):
    """Retrieve one audit event using its audit ID."""

    try:
        event = get_audit_event(audit_id)

        if event is None:
            raise HTTPException(
                status_code=404,
                detail="Audit event not found.",
            )

        return event

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve audit event.",
        )


# ---------------------------------------------------------
# Phase 5.5.2 - Response Execution Verification API
# ---------------------------------------------------------

@router.get("/api/response/verify/{recommendation_id}")
async def verify_response(recommendation_id: str):
    """Verify a saved response execution record."""

    try:
        return verify_response_execution(
            recommendation_id=recommendation_id
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Response verification service is unavailable.",
        )
