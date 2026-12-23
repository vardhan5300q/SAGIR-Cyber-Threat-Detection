"""Demo-data ingestion route.

POST /api/ingest loads clearly labelled synthetic events. It never clears
existing Neo4j or ChromaDB data; use a dedicated database reset procedure
only after making a backup.
"""

from fastapi import APIRouter, HTTPException
from backend.ingestion.mock_logs import generate_mock_logs
from backend.ingestion.parser import parse_log_entries
from backend.ingestion.loader import load_to_neo4j, load_to_chroma
from backend.models.schemas import IngestResponse

router = APIRouter()


@router.post("/api/ingest", response_model=IngestResponse)
async def ingest_demo_data():
    """Load synthetic demo events without deleting previously ingested data."""
    try:
        raw_logs = generate_mock_logs(120)
        parsed = parse_log_entries(raw_logs)
        neo4j_counts = load_to_neo4j(parsed)
        logs_embedded = load_to_chroma(parsed["log_entries"])

        return IngestResponse(
            nodes_created=neo4j_counts["nodes_created"],
            edges_created=neo4j_counts["edges_created"],
            logs_embedded=logs_embedded,
            message=(
                f"Loaded {len(raw_logs)} synthetic demo logs; "
                f"{neo4j_counts['nodes_created']} node operations, "
                f"{neo4j_counts['edges_created']} relationship operations, "
                f"{logs_embedded} vector records. Existing data was preserved."
            ),
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Demo ingestion failed: {str(exc)}") from exc
