"""
Adaptive retrieval strategy selection for SAGIR.

Selects vector, graph, or hybrid retrieval using simple rules.
Evaluates retrieved evidence and recommends one fallback attempt.

This module does not execute database queries.
"""

import re
from dataclasses import dataclass
from typing import Any


VECTOR = "vector"
GRAPH = "graph"
HYBRID = "hybrid"

MIN_EVIDENCE_SCORE = 0.35
MIN_EVIDENCE_COUNT = 1


@dataclass
class RetrievalPlan:
    strategy: str
    reason: str


@dataclass
class EvidenceAssessment:
    sufficient: bool
    evidence_count: int
    average_score: float
    reason: str
    fallback_strategy: str | None = None


# Terms indicating semantic searches over security events.
VECTOR_PATTERNS = [
    r"\blog\b",
    r"\blogs\b",
    r"\bevent\b",
    r"\bevents\b",
    r"\bsignature\b",
    r"\berror\b",
    r"\balert\b",
    r"\balerts\b",
    r"\bmessage\b",
    r"\bmessages\b",
    r"\bwhat happened\b",
    r"\bfind\b",
    r"\bsearch\b",
]

# Terms indicating graph relationship investigations.
GRAPH_PATTERNS = [
    r"\brelationship\b",
    r"\brelationships\b",
    r"\bconnected\b",
    r"\bconnection\b",
    r"\bconnections\b",
    r"\battack path\b",
    r"\battack chain\b",
    r"\bblast radius\b",
    r"\bthreat actor\b",
    r"\bthreat actors\b",
    r"\basset\b",
    r"\bassets\b",
    r"\bvulnerability\b",
    r"\bvulnerabilities\b",
    r"\bwhich .*target",
    r"\bwho .*target",
    r"\brelated to\b",
    r"\bgraph\b",
]

# Questions that normally need both event evidence and graph context.
HYBRID_PATTERNS = [
    r"\binvestigate\b",
    r"\binvestigation\b",
    r"\bcorrelate\b",
    r"\bcorrelation\b",
    r"\bacross .*logs\b",
    r"\bacross .*events\b",
    r"\btrace\b",
    r"\bexplain .*attack\b",
    r"\banalyze .*ip\b",
    r"\banalyse .*ip\b",
    r"\bshow .*activity\b",
    r"\bincident\b",
]


def _matches_any(query: str, patterns: list[str]) -> bool:
    """Check whether a query matches any configured intent pattern."""
    return any(re.search(pattern, query) for pattern in patterns)


def classify_query(query: str) -> RetrievalPlan:
    """
    Classify a security investigation question.

    Hybrid patterns take priority because these questions usually
    need both semantic event evidence and graph relationships.
    """
    clean_query = " ".join(query.lower().split())

    if not clean_query:
        return RetrievalPlan(
            strategy=HYBRID,
            reason="Empty query; use both retrieval sources as a safe default.",
        )

    if _matches_any(clean_query, HYBRID_PATTERNS):
        return RetrievalPlan(
            strategy=HYBRID,
            reason="The question appears to require event correlation and graph context.",
        )

    has_vector_intent = _matches_any(clean_query, VECTOR_PATTERNS)
    has_graph_intent = _matches_any(clean_query, GRAPH_PATTERNS)

    # An IP address alone is not enough to decide the retrieval method.
    has_ip = bool(
        re.search(
            r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
            clean_query,
        )
    )

    if has_vector_intent and has_graph_intent:
        return RetrievalPlan(
            strategy=HYBRID,
            reason="The question contains both event-search and graph-investigation intent.",
        )

    if has_graph_intent or has_ip:
        return RetrievalPlan(
            strategy=GRAPH,
            reason="The question appears to focus on IP or graph relationships.",
        )

    if has_vector_intent:
        return RetrievalPlan(
            strategy=VECTOR,
            reason="The question appears to focus on searching security events.",
        )

    return RetrievalPlan(
        strategy=HYBRID,
        reason="The question is ambiguous; use both retrieval sources.",
    )


def evaluate_evidence(
    results: list[dict[str, Any]],
    min_score: float = MIN_EVIDENCE_SCORE,
) -> EvidenceAssessment:
    """
    Evaluate vector-search results using deterministic heuristics.

    This is a basic relevance check, not a trained relevance model.
    """
    valid_results = []

    for result in results:
        metadata = result.get("metadata") or {}

        # Exclude evidence explicitly flagged by the existing RAG guard.
        if metadata.get("injection_flagged") is True:
            continue

        try:
            score = float(result.get("score", 0.0))
        except (TypeError, ValueError):
            continue

        if score >= min_score and result.get("text"):
            valid_results.append(score)

    count = len(valid_results)
    average = sum(valid_results) / count if count else 0.0

    sufficient = count >= MIN_EVIDENCE_COUNT

    if sufficient:
        reason = "At least one result passed the configured similarity threshold."
        fallback = None
    else:
        reason = "No usable vector evidence passed the configured similarity threshold."
        fallback = HYBRID

    return EvidenceAssessment(
        sufficient=sufficient,
        evidence_count=count,
        average_score=round(average, 4),
        reason=reason,
        fallback_strategy=fallback,
    )


def get_fallback_strategy(current_strategy: str) -> str | None:
    """Return one alternative strategy for a failed retrieval attempt."""
    fallback_map = {
        VECTOR: HYBRID,
        GRAPH: HYBRID,
        HYBRID: None,
    }
    return fallback_map.get(current_strategy)

