
"""SAGIR Phase 4 - Read-only graph investigation.

Discovers connected assets, vulnerabilities, threat actors,
and log events through existing Neo4j relationships.

Traversal is bounded, cyclic paths are excluded, and equivalent
paths are deduplicated without changing relationship direction.
"""

import ipaddress
import json
import time
from typing import Any

from backend.graph.neo4j_client import neo4j_client
from backend.models.graph_investigation_schemas import (
    AttackPath,
    GraphInvestigationResponse,
    GraphNode,
    GraphRelationship,
)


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

MAX_DEPTH = 3
MAX_PATHS = 100


def _validate_ip(source_ip: str) -> str:
    """Validate and normalize an IP address."""
    try:
        return str(ipaddress.ip_address(source_ip))
    except (ValueError, TypeError) as exc:
        raise ValueError(
            "A valid source IP address is required"
        ) from exc


def _resolve_node_name(
    properties: dict[str, Any],
    element_id: str,
) -> str:
    """Return a readable node name."""
    return str(
        properties.get("name")
        or properties.get("hostname")
        or properties.get("address")
        or properties.get("cve_id")
        or properties.get("event_type")
        or properties.get("id")
        or element_id
    )


def _convert_node(data: dict[str, Any]) -> GraphNode:
    """Convert Neo4j node data to a response node."""
    properties = data.get("properties") or {}
    node_id = str(data.get("element_id") or "")

    return GraphNode(
        node_id=node_id,
        labels=data.get("labels") or [],
        name=_resolve_node_name(properties, node_id),
        properties=properties,
    )


def _convert_relationship(
    data: dict[str, Any],
) -> GraphRelationship:
    """Convert Neo4j relationship data to a response relationship."""
    return GraphRelationship(
        source_node_id=str(data.get("source_id") or ""),
        target_node_id=str(data.get("target_id") or ""),
        relationship_type=str(
            data.get("relationship_type") or "UNKNOWN"
        ),
        properties=data.get("properties") or {},
    )


def _build_path_description(
    relationships: list[GraphRelationship],
) -> str:
    """Describe the relationships observed in a path."""
    relationship_types = [
        item.relationship_type for item in relationships
    ]

    return (
        "Observed graph relationships: "
        + " -> ".join(relationship_types)
        + ". These connections do not independently prove "
        "that an attack occurred."
    )


def _canonical_path_key(
    node_ids: list[str],
    relationships: list[GraphRelationship],
) -> tuple:
    """Build a stable key for equivalent graph paths.

    Node ordering and edge ordering are normalized for comparison.
    Relationship direction and properties are retained.

    This allows the same underlying route to be recognized when
    Neo4j returns it in a different traversal order.
    """
    edge_signatures = []

    for relationship in relationships:
        properties = json.dumps(
            relationship.properties,
            sort_keys=True,
            default=str,
            separators=(",", ":"),
        )

        edge_signatures.append(
            (
                relationship.source_node_id,
                relationship.target_node_id,
                relationship.relationship_type,
                properties,
            )
        )

    return (
        tuple(sorted(node_ids)),
        tuple(sorted(edge_signatures)),
    )


def _run_graph_traversal(
    source_ip: str,
    depth: int,
    max_paths: int,
) -> list[dict[str, Any]]:
    """Retrieve bounded paths without repeated nodes."""

    # Depth is validated before being inserted into the query.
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

    // Reject any path that visits a node more than once.
    AND ALL(n IN nodes(p)
        WHERE SINGLE(m IN nodes(p)
            WHERE elementId(m) = elementId(n)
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
    """Investigate graph relationships connected to an IP."""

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

    related_assets: dict[str, GraphNode] = {}
    related_vulnerabilities: dict[str, GraphNode] = {}
    related_threat_actors: dict[str, GraphNode] = {}

    attack_paths: list[AttackPath] = []
    seen_paths: set[tuple] = set()

    for record in records:
        raw_nodes = record.get("path_nodes") or []
        raw_relationships = (
            record.get("path_relationships") or []
        )

        path_nodes = [
            _convert_node(item) for item in raw_nodes
        ]

        path_relationships = [
            _convert_relationship(item)
            for item in raw_relationships
        ]

        if len(path_nodes) < 2 or not path_relationships:
            continue

        # Defensive cycle check in Python as well.
        node_ids = [node.node_id for node in path_nodes]

        if len(node_ids) != len(set(node_ids)):
            continue

        # Deduplicate equivalent paths while preserving
        # relationship direction and relationship properties.
        path_key = _canonical_path_key(
            node_ids,
            path_relationships,
        )

        if path_key in seen_paths:
            continue

        seen_paths.add(path_key)

        # Collect unique nodes and related entities.
        for node in path_nodes:
            nodes_by_id[node.node_id] = node

            if "Asset" in node.labels:
                related_assets[node.node_id] = node

            if "Vulnerability" in node.labels:
                related_vulnerabilities[node.node_id] = node

            if "ThreatActor" in node.labels:
                related_threat_actors[node.node_id] = node

        # Collect unique directed relationships.
        for relationship in path_relationships:
            key = (
                relationship.source_node_id,
                relationship.target_node_id,
                relationship.relationship_type,
                json.dumps(
                    relationship.properties,
                    sort_keys=True,
                    default=str,
                    separators=(",", ":"),
                ),
            )

            relationships_by_key[key] = relationship

        # Extract supporting event IDs from LogEntry nodes.
        supporting_event_ids = list(
            dict.fromkeys(
                str(node.properties["id"])
                for node in path_nodes
                if (
                    "LogEntry" in node.labels
                    and node.properties.get("id")
                )
            )
        )

        attack_paths.append(
            AttackPath(
                path_id=f"graph-path-{len(attack_paths) + 1}",
                nodes=path_nodes,
                relationships=path_relationships,
                description=_build_path_description(
                    path_relationships
                ),
                confidence="low",
                supporting_event_ids=supporting_event_ids,
            )
        )

    # Generate investigation findings.
    findings = []

    if related_assets:
        findings.append(
            f"Found {len(related_assets)} connected asset(s)."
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
            f"Retrieved {len(attack_paths)} unique, "
            "cycle-free graph path(s)."
        )

    if not attack_paths:
        message = (
            "No connected graph paths were found. "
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
