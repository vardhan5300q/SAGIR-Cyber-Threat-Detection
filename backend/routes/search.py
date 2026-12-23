"""
Vanguard Sentinel — Search Route
POST /api/search — Semantic search over log entries via ChromaDB.
"""

from fastapi import APIRouter, HTTPException
from backend.vectorstore.chroma_client import chroma_client
from backend.models.schemas import SearchRequest, SearchResponse, SearchResult

router = APIRouter()


@router.post("/api/search", response_model=SearchResponse)
async def semantic_search(request: SearchRequest) -> SearchResponse:
    """Perform semantic search over embedded log entries."""
    try:
        results = chroma_client.search(query=request.query, top_k=request.top_k)
        if request.min_score is not None:
            results = [r for r in results if r["score"] >= request.min_score]
        formatted_results = [SearchResult(**r) for r in results]
        return SearchResponse(
            results=formatted_results,
            total=len(formatted_results),
            query=request.query,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")

