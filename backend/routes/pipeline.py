
"""
Vanguard Sentinel — Live Data Pipeline Routes

Webhook endpoints for ingesting real log data from external sources:
  - POST /api/ingest/webhook
  - POST /api/ingest/webhook/batch
  - POST /api/ingest/syslog
  - POST /api/ingest/cloudtrail
  - POST /api/ingest/suricata
  - POST /api/ingest/suricata/batch
  - GET  /api/graph-investigation/{source_ip}
  - GET  /api/chronological-investigation/{source_ip}

Each ingestion endpoint parses incoming data, writes to Neo4j + ChromaDB,
and broadcasts a NEW_EVENT over WebSockets.
"""

from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, timezone
import uuid

from backend.graph.neo4j_client import neo4j_client
from backend.vectorstore.chroma_client import chroma_client
from backend.realtime.ws_manager import ws_manager
from backend.ingestion.suricata import normalize_suricata_event

# Phase 4: Graph investigation
from backend.agentic.graph_investigation import investigate_source_ip

# Phase 4.2: Chronological graph correlation
from backend.agentic.chronological_investigation import (
    investigate_chronologically,
)

router = APIRouter()


# ─── Schemas ──────────────────────────────────────────────

class WebhookLog(BaseModel):
    """Generic structured log entry from any source."""

    event_type: str
    severity: str = "medium"
    source_ip: Optional[str] = None
    target_asset: Optional[str] = None
    threat_actor: Optional[str] = None
    cve_id: Optional[str] = None
    description: str
    timestamp: Optional[str] = None
    metadata: Optional[dict] = Field(default_factory=dict)
    raw_payload: Optional[dict] = None
    environment: Optional[str] = None


class SyslogEntry(BaseModel):
    """Standard syslog message."""

    facility: Optional[int] = None
    severity: Optional[int] = None
    hostname: str
    message: str
    app_name: Optional[str] = None
    timestamp: Optional[str] = None


class CloudTrailEvent(BaseModel):
    """Simplified AWS CloudTrail event."""

    eventName: str
    eventSource: str
    awsRegion: Optional[str] = None
    sourceIPAddress: Optional[str] = None
    userIdentity: Optional[dict] = Field(default_factory=dict)
    requestParameters: Optional[dict] = Field(default_factory=dict)
    responseElements: Optional[dict] = Field(default_factory=dict)
    eventTime: Optional[str] = None


class BatchWebhookPayload(BaseModel):
    """Accept multiple logs at once for batch ingestion."""

    logs: List[WebhookLog]


class SuricataBatchPayload(BaseModel):
    """Bounded batch of decoded Suricata EVE JSON objects."""

    events: List[dict] = Field(..., min_length=1, max_length=50)


# ─── Helpers ──────────────────────────────────────────────

async def _persist_and_broadcast(event: dict):
    """Persist an event using the canonical ontology and broadcast it."""

    event_id = event.get("id") or str(uuid.uuid4())
    event["id"] = event_id

    try:
        neo4j_params = dict(event)

        for property_name in (
            "event_type",
            "severity",
            "timestamp",
            "description",
            "source_ip",
            "destination_ip",
            "source_port",
            "destination_port",
            "protocol",
            "flow_id",
            "signature",
            "signature_id",
            "category",
        ):
            neo4j_params.setdefault(property_name, None)

        neo4j_params["source"] = event.get("source") or "webhook"

        neo4j_client.run_cypher(
            """
            MERGE (le:LogEntry {id: $id})
            SET le.event_type = $event_type,
                le.severity = $severity,
                le.timestamp = $timestamp,
                le.raw_text = $description,
                le.description = $description,
                le.source = $source,
                le.source_ip = $source_ip,
                le.destination_ip = $destination_ip,
                le.source_port = $source_port,
                le.destination_port = $destination_port,
                le.protocol = $protocol,
                le.flow_id = $flow_id,
                le.signature = $signature,
                le.signature_id = $signature_id,
                le.category = $category
            """,
            neo4j_params,
        )

        # Source IP relationship
        if event.get("source_ip"):
            neo4j_client.run_cypher(
                """
                MERGE (ip:IPAddress {address: $source_ip})
                MERGE (le:LogEntry {id: $id})
                MERGE (le)-[:LOGGED_FROM]->(ip)
                """,
                {
                    "source_ip": event["source_ip"],
                    "id": event_id,
                },
            )

        # Observed destination IP relationship
        if event.get("destination_ip"):
            neo4j_client.run_cypher(
                """
                MERGE (ip:IPAddress {address: $destination_ip})
                MERGE (le:LogEntry {id: $id})
                MERGE (le)-[:OBSERVED_DESTINATION]->(ip)
                """,
                {
                    "destination_ip": event["destination_ip"],
                    "id": event_id,
                },
            )

        # Asset relationship
        if event.get("target_asset"):
            neo4j_client.run_cypher(
                """
                MERGE (a:Asset {hostname: $target_asset})
                MERGE (le:LogEntry {id: $id})
                MERGE (a)-[:HAS_LOG]->(le)
                """,
                {
                    "target_asset": event["target_asset"],
                    "id": event_id,
                },
            )

        # Source IP targets asset
        if event.get("source_ip") and event.get("target_asset"):
            neo4j_client.run_cypher(
                """
                MATCH (ip:IPAddress {address: $source_ip})
                MATCH (a:Asset {hostname: $target_asset})
                MERGE (ip)-[:TARGETS]->(a)
                """,
                {
                    "source_ip": event["source_ip"],
                    "target_asset": event["target_asset"],
                },
            )

        # Threat actor relationship
        if event.get("threat_actor"):
            neo4j_client.run_cypher(
                "MERGE (:ThreatActor {name: $threat_actor})",
                {
                    "threat_actor": event["threat_actor"],
                },
            )

            if event.get("source_ip"):
                neo4j_client.run_cypher(
                    """
                    MATCH (ta:ThreatActor {name: $threat_actor})
                    MATCH (ip:IPAddress {address: $source_ip})
                    MERGE (ta)-[:USES_IP]->(ip)
                    """,
                    {
                        "threat_actor": event["threat_actor"],
                        "source_ip": event["source_ip"],
                    },
                )

        # Vulnerability relationships
        if event.get("cve_id"):
            neo4j_client.run_cypher(
                "MERGE (:Vulnerability {cve_id: $cve_id})",
                {
                    "cve_id": event["cve_id"],
                },
            )

            if event.get("target_asset"):
                neo4j_client.run_cypher(
                    """
                    MATCH (v:Vulnerability {cve_id: $cve_id})
                    MATCH (a:Asset {hostname: $target_asset})
                    MERGE (v)-[:AFFECTS]->(a)
                    """,
                    {
                        "cve_id": event["cve_id"],
                        "target_asset": event["target_asset"],
                    },
                )

            if event.get("threat_actor"):
                neo4j_client.run_cypher(
                    """
                    MATCH (ta:ThreatActor {name: $threat_actor})
                    MATCH (v:Vulnerability {cve_id: $cve_id})
                    MERGE (ta)-[:EXPLOITS]->(v)
                    """,
                    {
                        "threat_actor": event["threat_actor"],
                        "cve_id": event["cve_id"],
                    },
                )

        # Store event description in ChromaDB
        vector_metadata = {
            "event_id": event_id,
            "event_type": event.get("event_type", "unknown"),
            "severity": event.get("severity", "medium"),
            "source": event.get("source") or "webhook",
            "source_type": event.get("source_type") or "webhook_event",
            "trust_level": event.get("trust_level") or "observed_unverified",
            "source_ip": event.get("source_ip"),
            "destination_ip": event.get("destination_ip"),
            "source_port": event.get("source_port"),
            "destination_port": event.get("destination_port"),
            "protocol": event.get("protocol"),
            "signature_id": event.get("signature_id"),
        }

        vector_metadata = {
            key: value
            for key, value in vector_metadata.items()
            if value is not None
        }

        chroma_client.add_documents(
            texts=[event.get("description", "")],
            metadatas=[vector_metadata],
            ids=[f"{event.get('source') or 'webhook'}-{event_id}"],
        )

        # Broadcast new event
        await ws_manager.broadcast({
            "type": "NEW_EVENT",
            "data": {
                "event": event,
                "subgraph": {
                    "nodes": [
                        {
                            "id": f"log-{event_id}",
                            "label": "LogEntry",
                            "name": event.get("event_type", "LogEntry"),
                            "properties": event,
                        }
                    ],
                    "links": [],
                },
            },
        })

    except Exception as exc:
        print(f"[WARN] Pipeline persist failed: {exc}")
        raise


# ─── Ingestion Endpoints ──────────────────────────────────

@router.post("/api/ingest/webhook")
async def ingest_webhook(log: WebhookLog):
    """Ingest a single structured log entry from any webhook source."""

    event = log.model_dump()
    event["id"] = str(uuid.uuid4())[:8]
    event["timestamp"] = (
        event.get("timestamp")
        or datetime.now(timezone.utc).isoformat()
    )

    await _persist_and_broadcast(event)

    return {
        "status": "ingested",
        "id": event["id"],
    }


@router.post("/api/ingest/webhook/batch")
async def ingest_webhook_batch(payload: BatchWebhookPayload):
    """Ingest multiple log entries at once."""

    results = []

    for log in payload.logs:
        event = log.model_dump()
        event["id"] = str(uuid.uuid4())
        event["timestamp"] = (
            event.get("timestamp")
            or datetime.now(timezone.utc).isoformat()
        )

        try:
            await _persist_and_broadcast(event)
            results.append({
                "id": event["id"],
                "status": "ok",
            })

        except Exception as exc:
            results.append({
                "id": event["id"],
                "status": "error",
                "detail": str(exc),
            })

    return {
        "ingested": len([
            result
            for result in results
            if result["status"] == "ok"
        ]),
        "total": len(results),
        "results": results,
    }


@router.post("/api/ingest/syslog")
async def ingest_syslog(entry: SyslogEntry):
    """Ingest a syslog-formatted message. Auto-classifies severity."""

    syslog_severity_map = {
        0: "critical",
        1: "critical",
        2: "critical",
        3: "high",
        4: "high",
        5: "medium",
        6: "low",
        7: "low",
    }

    severity = syslog_severity_map.get(
        entry.severity,
        "medium",
    )

    event = {
        "id": str(uuid.uuid4())[:8],
        "event_type": "syslog",
        "severity": severity,
        "target_asset": entry.hostname,
        "description": entry.message,
        "timestamp": (
            entry.timestamp
            or datetime.now(timezone.utc).isoformat()
        ),
    }

    await _persist_and_broadcast(event)

    return {
        "status": "ingested",
        "id": event["id"],
        "mapped_severity": severity,
    }


@router.post("/api/ingest/cloudtrail")
async def ingest_cloudtrail(event_data: CloudTrailEvent):
    """Ingest an AWS CloudTrail event."""

    dangerous_events = {
        "ConsoleLogin",
        "StopInstances",
        "DeleteBucket",
        "PutBucketPolicy",
        "CreateUser",
        "AttachUserPolicy",
    }

    severity = (
        "high"
        if event_data.eventName in dangerous_events
        else "medium"
    )

    user = event_data.userIdentity.get(
        "arn",
        event_data.userIdentity.get("userName", "unknown"),
    )

    event = {
        "id": str(uuid.uuid4())[:8],
        "event_type": f"cloudtrail_{event_data.eventName}",
        "severity": severity,
        "source_ip": event_data.sourceIPAddress,
        "threat_actor": user,
        "description": (
            f"CloudTrail: {event_data.eventName} "
            f"from {event_data.eventSource} by {user}"
        ),
        "timestamp": (
            event_data.eventTime
            or datetime.now(timezone.utc).isoformat()
        ),
    }

    await _persist_and_broadcast(event)

    return {
        "status": "ingested",
        "id": event["id"],
        "event": event_data.eventName,
    }


@router.post("/api/ingest/suricata")
async def ingest_suricata(payload: dict = Body(...)):
    """Ingest one decoded Suricata EVE JSON event."""

    try:
        event = normalize_suricata_event(payload)

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    event["timestamp"] = (
        event.get("timestamp")
        or datetime.now(timezone.utc).isoformat()
    )

    await _persist_and_broadcast(event)

    return {
        "status": "ingested",
        "id": event["id"],
        "event_type": event["event_type"],
        "severity": event["severity"],
        "source_ip": event.get("source_ip"),
        "destination_ip": event.get("destination_ip"),
    }


@router.post("/api/ingest/suricata/batch")
async def ingest_suricata_batch(payload: SuricataBatchPayload):
    """Ingest up to 50 decoded Suricata EVE JSON events."""

    results = []

    for raw_event in payload.events:
        try:
            event = normalize_suricata_event(raw_event)

            event["timestamp"] = (
                event.get("timestamp")
                or datetime.now(timezone.utc).isoformat()
            )

            await _persist_and_broadcast(event)

            results.append({
                "id": event["id"],
                "status": "ok",
                "event_type": event["event_type"],
            })

        except ValueError as exc:
            results.append({
                "status": "error",
                "detail": str(exc),
            })

        except Exception:
            results.append({
                "status": "error",
                "detail": "Event persistence failed",
            })

    return {
        "ingested": sum(
            1
            for item in results
            if item["status"] == "ok"
        ),
        "total": len(results),
        "results": results,
    }


# ─── Phase 4: Graph Investigation Endpoint ────────────────

@router.get("/api/graph-investigation/{source_ip}")
def graph_investigation(
    source_ip: str,
    depth: int = 3,
    max_paths: int = 50,
):
    """Investigate graph relationships connected to a source IP.

    Performs bounded, read-only Neo4j graph traversal.
    """

    try:
        return investigate_source_ip(
            source_ip=source_ip,
            depth=depth,
            max_paths=max_paths,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Graph investigation is currently unavailable.",
        )


# ─── Phase 4.2: Chronological Investigation Endpoint ──────

@router.get("/api/chronological-investigation/{source_ip}")
def chronological_investigation(
    source_ip: str,
    limit: int = 200,
    depth: int = 3,
    max_paths: int = 50,
):
    """Combine chronological event correlation with graph investigation.

    Returns an ordered event timeline, correlated findings,
    heuristic risk assessment, and related graph evidence.
    """

    try:
        return investigate_chronologically(
            source_ip=source_ip,
            limit=limit,
            depth=depth,
            max_paths=max_paths,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Chronological investigation is currently unavailable.",
        )
