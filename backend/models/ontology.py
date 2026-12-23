"""
Vanguard Sentinel — Ontology Definitions
Defines the Neo4j node labels, relationship types, and their properties.
"""

from typing import Optional

# ─── Node Labels ──────────────────────────────────────────

NODE_LABELS = {
    "ThreatActor": {
        "properties": ["id", "name", "alias", "threat_level", "first_seen"],
        "color": "#ef4444",       # Red
        "icon": "🎭",
    },
    "IPAddress": {
        "properties": ["id", "address", "geo_location", "is_malicious", "asn"],
        "color": "#f59e0b",       # Amber
        "icon": "🌐",
    },
    "Asset": {
        "properties": ["id", "hostname", "os", "criticality", "department"],
        "color": "#3b82f6",       # Blue
        "icon": "💻",
    },
    "Vulnerability": {
        "properties": ["id", "cve_id", "cvss_score", "description", "severity"],
        "color": "#a855f7",       # Purple
        "icon": "🔓",
    },
    "LogEntry": {
        "properties": ["id", "timestamp", "raw_text", "event_type", "severity"],
        "color": "#6b7280",       # Gray
        "icon": "📋",
    },
}

# ─── Relationship Types ───────────────────────────────────

RELATIONSHIP_TYPES = {
    "USES_IP": {
        "source": "ThreatActor",
        "target": "IPAddress",
        "properties": ["first_seen", "count"],
    },
    "TARGETS": {
        "source": "IPAddress",
        "target": "Asset",
        "properties": ["attack_type", "count"],
    },
    "EXPLOITS": {
        "source": "ThreatActor",
        "target": "Vulnerability",
        "properties": ["success"],
    },
    "AFFECTS": {
        "source": "Vulnerability",
        "target": "Asset",
        "properties": ["patched"],
    },
    "HAS_LOG": {
        "source": "Asset",
        "target": "LogEntry",
        "properties": ["correlation_id"],
    },
    "LOGGED_FROM": {
        "source": "LogEntry",
        "target": "IPAddress",
        "properties": ["correlation_id"],
    },
    "OBSERVED_DESTINATION": {
        "source": "LogEntry",
        "target": "IPAddress",
        "properties": [],
    },
}


# ─── Schema Description (for LLM prompts) ────────────────

def is_valid_label(label: str) -> bool:
    """Return True if label is a recognized Neo4j node label in the ontology."""
    return label in NODE_LABELS


def get_relationship_types() -> list[str]:
    """Return all defined relationship type names in the ontology."""
    return list(RELATIONSHIP_TYPES.keys())


def get_node_labels() -> list[str]:
    """Return all defined node label names in the ontology."""
    return list(NODE_LABELS.keys())

def get_node_color(label: str) -> str:
    """Returns the theme color hex for a given node label with fallback."""
    return NODE_LABELS.get(label, {}).get("color", "#94a3b8")


def get_node_icon(label: str) -> str:
    """Returns the display icon/emoji for a given node label with fallback."""
    return NODE_LABELS.get(label, {}).get("icon", "📌")


def get_node_properties(label: str) -> list[str]:
    """Returns the list of defined property names for a node label."""
    return list(NODE_LABELS.get(label, {}).get("properties", []))


def is_valid_relationship(
    rel_type: str,
    source_label: Optional[str] = None,
    target_label: Optional[str] = None,
) -> bool:
    """Validate a relationship type and, when provided, its source and target node labels."""
    rel = RELATIONSHIP_TYPES.get(rel_type)
    if not rel:
        return False
    if source_label is not None and rel.get("source") != source_label:
        return False
    if target_label is not None and rel.get("target") != target_label:
        return False
    return True


def get_schema_description() -> str:
    """Returns a human-readable schema description for LLM context."""
    lines = ["=== Neo4j Graph Schema ===\n", "Node Labels:"]
    for label, info in NODE_LABELS.items():
        props = ", ".join(info["properties"])
        lines.append(f"  ({label}) — properties: {props}")

    lines.append("\nRelationship Types:")
    for rel, info in RELATIONSHIP_TYPES.items():
        props = ", ".join(info["properties"]) if info["properties"] else "none"
        lines.append(f"  (:{info['source']})-[:{rel}]->(:{info['target']}) — properties: {props}")

    return "\n".join(lines)

