
"""SAGIR Phase 5 - Response recommendations and human approvals."""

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

router = APIRouter()


class ApprovalSubmission(BaseModel):
    source_ip: str
    recommendation_id: str = Field(min_length=1)
    submitted_by: str = Field(min_length=1, max_length=100)


class ApprovalDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer_id: str = Field(min_length=1, max_length=100)
    reason: Optional[str] = Field(default="", max_length=1000)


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
        raise HTTPException(status_code=422, detail=str(exc))

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Response recommendation service is unavailable.",
        )


@router.post("/api/response/approvals")
async def create_approval(payload: ApprovalSubmission):
    """Submit an existing server-generated recommendation for review."""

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
        raise HTTPException(status_code=422, detail=str(exc))

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to submit approval request.",
        )


@router.get("/api/response/approvals")
async def get_approvals(
    status: Optional[Literal["pending", "approved", "rejected"]] = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    """List approval records, optionally filtered by status."""

    try:
        records = list_approvals(status=status, limit=limit)

        return {
            "status": "success",
            "total": len(records),
            "approvals": records,
        }

    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve approval records.",
        )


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


@router.post(
    "/api/response/approvals/{recommendation_id}/decision"
)
async def make_approval_decision(
    recommendation_id: str,
    payload: ApprovalDecision,
):
    """Approve or reject a pending recommendation.

    This endpoint records a decision only.
    It does not execute response actions.
    """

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
        raise HTTPException(status_code=409, detail=str(exc))

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to record approval decision.",
        )
