
"""SAGIR Phase 3 - Threat correlation API routes."""

from fastapi import APIRouter, HTTPException, Query

from backend.agentic.threat_correlation import correlate_source_ip
from backend.models.correlation_schemas import CorrelationResponse

router = APIRouter()


@router.get(
    "/api/correlation/{source_ip}",
    response_model=CorrelationResponse,
    tags=["Threat Correlation"],
)
async def correlate_ip(
    source_ip: str,
    limit: int = Query(default=200, ge=1, le=500),
):
    """Correlate security events associated with a source IP."""

    try:
        return correlate_source_ip(
            source_ip=source_ip,
            limit=limit,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        # Do not expose database credentials or internal errors.
        raise HTTPException(
            status_code=503,
            detail="Threat correlation service is temporarily unavailable.",
        )
