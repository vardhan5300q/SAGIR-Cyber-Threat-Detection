
"""SAGIR Phase 5.5 - Incident Management API."""

from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.agentic.incident_store import (
    create_incident,
    get_incident,
    list_incidents,
    update_incident_status,
    add_incident_note,
    link_recommendation,
    link_execution,
)


router = APIRouter()


# ---------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------

IncidentStatus = Literal[
    "open",
    "under_investigation",
    "resolved",
    "unresolved",
]


class IncidentCreate(BaseModel):
    source_ip: str
    description: str = Field(min_length=1, max_length=4000)
    created_by: str = Field(min_length=1, max_length=100)
    recommendation_ids: list[str] = Field(default_factory=list)
    execution_ids: list[str] = Field(default_factory=list)


class IncidentStatusUpdate(BaseModel):
    status: IncidentStatus
    actor: str = Field(min_length=1, max_length=100)
    verification_status: Optional[str] = Field(
        default=None,
        max_length=100,
    )
    resolution_details: Optional[str] = Field(
        default=None,
        max_length=4000,
    )


class IncidentNote(BaseModel):
    note: str = Field(min_length=1, max_length=4000)
    actor: str = Field(min_length=1, max_length=100)


class RecommendationLink(BaseModel):
    recommendation_id: str = Field(min_length=1, max_length=100)


class ExecutionLink(BaseModel):
    execution_id: str = Field(min_length=1, max_length=100)


# ---------------------------------------------------------
# Create Incident
# ---------------------------------------------------------

@router.post("/api/incidents")
async def create_new_incident(payload: IncidentCreate):
    """Create a new incident with optional linked records."""

    try:
        return create_incident(
            source_ip=payload.source_ip,
            description=payload.description,
            created_by=payload.created_by,
            recommendation_ids=payload.recommendation_ids,
            execution_ids=payload.execution_ids,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to create incident.",
        )


# ---------------------------------------------------------
# List Incidents
# ---------------------------------------------------------

@router.get("/api/incidents")
async def get_incident_list(
    status: Optional[IncidentStatus] = None,
    source_ip: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    """List incidents with optional filters."""

    try:
        incidents = list_incidents(
            status=status,
            source_ip=source_ip,
            limit=limit,
        )

        return {
            "status": "success",
            "total": len(incidents),
            "incidents": incidents,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to retrieve incidents.",
        )


# ---------------------------------------------------------
# Get Individual Incident
# ---------------------------------------------------------

@router.get("/api/incidents/{incident_id}")
async def get_incident_details(incident_id: str):
    """Retrieve one incident with its linked records and history."""

    try:
        incident = get_incident(incident_id)

        if incident is None:
            raise HTTPException(
                status_code=404,
                detail="Incident not found.",
            )

        return incident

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
            detail="Unable to retrieve incident.",
        )


# ---------------------------------------------------------
# Update Incident Status
# ---------------------------------------------------------

@router.patch("/api/incidents/{incident_id}/status")
async def update_incident_outcome(
    incident_id: str,
    payload: IncidentStatusUpdate,
):
    """Update incident status and record the change in history."""

    try:
        return update_incident_status(
            incident_id=incident_id,
            status=payload.status,
            actor=payload.actor,
            verification_status=payload.verification_status,
            resolution_details=payload.resolution_details,
        )

    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="Incident not found.",
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to update incident status.",
        )


# ---------------------------------------------------------
# Add Investigation Note
# ---------------------------------------------------------

@router.post("/api/incidents/{incident_id}/notes")
async def create_incident_note(
    incident_id: str,
    payload: IncidentNote,
):
    """Add an investigation note to an incident."""

    try:
        return add_incident_note(
            incident_id=incident_id,
            note=payload.note,
            actor=payload.actor,
        )

    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="Incident not found.",
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to add investigation note.",
        )


# ---------------------------------------------------------
# Link Recommendation
# ---------------------------------------------------------

@router.post(
    "/api/incidents/{incident_id}/recommendations"
)
async def add_incident_recommendation(
    incident_id: str,
    payload: RecommendationLink,
):
    """Link a recommendation to an incident."""

    try:
        return link_recommendation(
            incident_id=incident_id,
            recommendation_id=payload.recommendation_id,
        )

    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="Incident not found.",
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to link recommendation.",
        )


# ---------------------------------------------------------
# Link Execution
# ---------------------------------------------------------

@router.post(
    "/api/incidents/{incident_id}/executions"
)
async def add_incident_execution(
    incident_id: str,
    payload: ExecutionLink,
):
    """Link an execution to an incident."""

    try:
        return link_execution(
            incident_id=incident_id,
            execution_id=payload.execution_id,
        )

    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="Incident not found.",
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unable to link execution.",
        )
