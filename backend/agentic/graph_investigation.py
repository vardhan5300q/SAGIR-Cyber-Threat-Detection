
"""SAGIR Phase 4 - Read-only graph investigation.

Traverses existing Neo4j relationships to identify connected
assets, vulnerabilities, threat actors, and supporting events.

This module does not create or modify graph data.
"""

import ipaddress
import time
from typing import Any

from backend.graph.neo4j_client import neo4j_client
from backend.models.graph_investigation_schemas import (
    AttackPath,
    GraphInvestigationResponse,
    GraphNode,
    GraphRelationship,
)


# Only relationships already used by the SAGIR ingestion pipeline.
ALLOWED_RELATIONSHIPS = [
    "USES_IP",
    "TARGETS",
    "EXPLOITS",
    "AFFECTS",
    "HAS_LOG",
    "LOGGED_FROM",
    "OBSERVED_DESTINATION",
]

ALLOWED_LABELS = [
    "ThreatActor",
    "IPAddress",
    "Asset",
    "Vulnerability",
    "LogEntry",
]

# Keep traversal bounded to prevent unnecessarily large investigations.
MAX_DEPTH = 3
MAX_PATHS = 100


def _validate_ip(source_ip: str) -> str:
    """Validate and normalize an IPv4 or IPv6 address."""
    try:
        return str(ipaddress.ip_address(source_ip))
    except (ValueError, TypeError) as exc:
        raise ValueError("A valid source IP address is required") from exc


def _resolve_node_name(properties: dict[str, Any], element_id: str) -> str:
    """Choose a readable node name without inventing attribution."""
    return str(
        properties.get("name")
        or properties.get("hostname")
        or properties.get("address")
        or properties.get("cve_id")
        or properties.get("event_type")
        or properties.get("id")
        or element_id
    )


def _convert_node(node_data: dict[str, Any]) -> GraphNode:
    """Convert a Neo4j node map into the API response schema."""
    properties = node_data.get("properties") or {}
    node_id = str(node_data.get("element_id") or "")

    return GraphNode(
        node_id=node_id,
        labels=node_data.get("labels") or [],
        name=_resolve_node_name(properties, node_id),
        properties=properties,
    )


def _convert_relationship(
    relationship_data: dict[str, Any],
) -> GraphRelationship:
    """Convert a Neo4j relationship map into the API response schema."""
    return GraphRelationship(
        source_node_id=str(relationship_data.get("source_id") or ""),
        target_node_id=str(relationship_data.get("target_id") or ""),
        relationship_type=str(
            relationship_data.get("relationship_type") or "UNKNOWN"
        ),
        properties=relationship_data.get("properties") or {},
    )


def _build_path_description(
    relationships: list[GraphRelationship],
) -> str:
    """Describe the observed relationships without claiming causation."""
    relationship_types = [
        relationship.relationship_type
        for relationship in relationships
    ]

    if not relationship_types:
        return "No relationship details available."

    return (
        "Observed graph path containing these relationships: "
        + " -> ".join(relationship_types)
        + ". These stored relationships do not independently prove "
          "that an attack occurred."
    )


def _run_graph_traversal(
    source_ip: str,
    depth: int,
    max_paths: int,
) -> list[dict[str, Any]]:
    """Retrieve bounded paths using read-only, parameterized Cypher.

    The depth is validated before being inserted into the query.
    All other variable values are passed as query parameters.
    """
    query = f"""
    MATCH p=(source:IPAddress {{address: $source_ip}})
             -[rels*1..{depth}]-(connected)

    WHERE ALL(r IN rels
        WHERE type(r) IN $allowed_relationships
    )
    AND ALL(n IN nodes(p)
        WHERE ANY(label IN labels(n)
            WHERE label IN $allowed_labels
        )
    )

    RETURN
        [
            n IN nodes(p) |
            {{
                element_id: elementId(n),
                labels: labels(n),
                properties: properties(n)
            }}
        ] AS path_nodes,

        [
            r IN relationships(p) |
            {{
                source_id: elementId(startNode(r)),
                target_id: elementId(endNode(r)),
                relationship_type: type(r),
                properties: properties(r)
            }}
        ] AS path_relationships

    ORDER BY length(p) ASC
    LIMIT $max_paths
    """

    return neo4j_client.run_read_cypher(
        query,
        {
            "source_ip": source_ip,
            "allowed_relationships": ALLOWED_RELATIONSHIPS,
            "allowed_labels": ALLOWED_LABELS,
            "max_paths": max_paths,
        },
    )


def investigate_source_ip(
    source_ip: str,
    depth: int = 3,
    max_paths: int = 50,
) -> GraphInvestigationResponse:
    """Investigate graph relationships connected to a source IP."""

    started = time.perf_counter()

    normalized_ip = _validate_ip(source_ip)

    if not 1 <= depth <= MAX_DEPTH:
        raise ValueError(
            f"depth must be between 1 and {MAX_DEPTH}"
        )

    if not 1 <= max_paths <= MAX_PATHS:
        raise ValueError(
            f"max_paths must be between 1 and {MAX_PATHS}"
        )

    records = _run_graph_traversal(
        source_ip=normalized_ip,
        depth=depth,
        max_paths=max_paths,
    )

    nodes_by_id: dict[str, GraphNode] = {}
    relationships_by_key: dict[tuple, GraphRelationship] = {}
    attack_paths: list[AttackPath] = []
    related_assets: dict[str, GraphNode] = {}
    related_vulnerabilities: dict[str, GraphNode] = {}
    related_threat_actors: dict[str, GraphNode] = {}

    for index, record in enumerate(records, start=1):
        raw_nodes = record.get("path_nodes") or []
        raw_relationships = record.get("path_relationships") or []

        path_nodes = [
            _convert_node(node)
            for node in raw_nodes
        ]

        path_relationships = [
            _convert_relationship(relationship)
            for relationship in raw_relationships
        ]

        if not path_nodes or not path_relationships:
            continue

        for node in path_nodes:
            nodes_by_id[node.node_id] = node

            if "Asset" in node.labels:
                related_assets[node.node_id] = node

            if "Vulnerability" in node.labels:
                related_vulnerabilities[node.node_id] = node

            if "ThreatActor" in node.labels:
                related_threat_actors[node.node_id] = node

        for relationship in path_relationships:
            key = (
                relationship.source_node_id,
                relationship.target_node_id,
                relationship.relationship_type,
            )
            relationships_by_key[key] = relationship

        supporting_event_ids = [
            str(node.properties["id"])
            for node in path_nodes
            if "LogEntry" in node.labels
            and node.properties.get("id")
        ]

        attack_paths.append(
            AttackPath(
                path_id=f"graph-path-{index}",
                nodes=path_nodes,
                relationships=path_relationships,
                description=_build_path_description(
                    path_relationships
                ),
                # A stored graph relationship is not proof of an attack.
                confidence="low",
                supporting_event_ids=supporting_event_ids,
            )
        )

    findings = []

    if related_assets:
        findings.append(
            f"Found {len(related_assets)} connected asset(s) "
            "through stored Neo4j relationships."
        )

    if related_vulnerabilities:
        findings.append(
            f"Found {len(related_vulnerabilities)} connected "
            "vulnerability record(s)."
        )

    if related_threat_actors:
        findings.append(
            f"Found {len(related_threat_actors)} connected "
            "threat actor record(s)."
        )

    if attack_paths:
        findings.append(
            f"Retrieved {len(attack_paths)} graph path(s) "
            "within the configured traversal depth."
        )

    if not records:
        message = (
            "No connected graph paths were found for this IP address. "
            "This does not establish that the IP is harmless."
        )
    else:
        message = (
            "Graph investigation completed. Review the returned "
            "relationships and supporting events manually. "
            "Graph connections alone do not prove malicious activity."
        )

    execution_time = round(
        (time.perf_counter() - started) * 1000,
        2,
    )

    return GraphInvestigationResponse(
        status="success",
        source_ip=normalized_ip,
        investigation_depth=depth,
        total_nodes=len(nodes_by_id),
        total_relationships=len(relationships_by_key),
        related_assets=list(related_assets.values()),
        related_vulnerabilities=list(
            related_vulnerabilities.values()
        ),
        related_threat_actors=list(
            related_threat_actors.values()
        ),
        attack_paths=attack_paths,
        findings=findings,
        message=message,
        execution_time_ms=execution_time,
    )
