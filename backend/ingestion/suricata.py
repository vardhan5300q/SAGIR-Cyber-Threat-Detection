"""
Suricata EVE JSON normalization.

This adapter accepts one decoded EVE JSON object. It deliberately preserves
source/destination IPs as observations and does not invent asset or actor
attribution.
"""
import hashlib
import ipaddress
import json
from typing import Any, Dict, Optional


MAX_EVE_EVENT_BYTES = 64 * 1024

SUPPORTED_EVENT_TYPES = {
    "alert", "anomaly", "dns", "http", "tls", "flow", "ssh", "fileinfo",
    "stats", "dhcp", "ftp", "smtp", "smb", "rdp", "nfs", "tftp",
    "ikev2", "quic", "netflow",
}


def _valid_ip(value: Any, field_name: str) -> Optional[str]:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError("{} must be a string IP address".format(field_name))
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        raise ValueError("{} is not a valid IP address".format(field_name))


def _valid_port(value: Any, field_name: str) -> Optional[int]:
    if value is None:
        return None
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise ValueError("{} must be an integer".format(field_name))
    if port < 0 or port > 65535:
        raise ValueError("{} must be between 0 and 65535".format(field_name))
    return port


def normalize_suricata_event(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Convert a Suricata EVE event into the project's normalized event shape."""
    if not isinstance(payload, dict):
        raise ValueError("Suricata event must be a JSON object")

    try:
        payload_size = len(json.dumps(payload, separators=(",", ":"), default=str).encode("utf-8"))
    except (TypeError, ValueError):
        raise ValueError("Suricata event must contain JSON-compatible values")
    if payload_size > MAX_EVE_EVENT_BYTES:
        raise ValueError("Suricata event exceeds the 64 KB size limit")

    event_type = str(payload.get("event_type") or "").lower()
    if event_type not in SUPPORTED_EVENT_TYPES:
        raise ValueError("Unsupported or missing Suricata event_type")

    source_ip = _valid_ip(payload.get("src_ip"), "src_ip")
    destination_ip = _valid_ip(payload.get("dest_ip"), "dest_ip")
    source_port = _valid_port(payload.get("src_port"), "src_port")
    destination_port = _valid_port(payload.get("dest_port"), "dest_port")

    alert = payload.get("alert") if isinstance(payload.get("alert"), dict) else {}
    priority = alert.get("severity")
    try:
        priority = int(priority) if priority is not None else None
    except (TypeError, ValueError):
        priority = None

    severity_map = {1: "high", 2: "medium", 3: "low", 4: "info"}
    severity = severity_map.get(priority, "medium")
    signature = alert.get("signature")
    category = alert.get("category")
    signature_id = alert.get("signature_id")

    details = [
        "Suricata {} event".format(event_type),
        "source={}{}".format(source_ip or "unknown", ":" + str(source_port) if source_port is not None else ""),
        "destination={}{}".format(destination_ip or "unknown", ":" + str(destination_port) if destination_port is not None else ""),
    ]
    if payload.get("proto"):
        details.append("protocol={}".format(str(payload.get("proto"))[:32]))
    if signature:
        details.append("signature={}".format(str(signature)[:500]))
    if category:
        details.append("category={}".format(str(category)[:200]))

    timestamp = payload.get("timestamp")
    if timestamp is not None and not isinstance(timestamp, str):
        raise ValueError("timestamp must be a string when provided")

    # Canonical hashing makes retries of the same EVE object idempotent.
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    event_id = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]

    return {
        "id": event_id,
        "event_type": "suricata_{}".format(event_type),
        "severity": severity,
        "timestamp": timestamp,
        "source": "suricata",
        "source_type": "suricata_eve_{}".format(event_type),
        "trust_level": "observed_unverified",
        "source_ip": source_ip,
        "destination_ip": destination_ip,
        "source_port": source_port,
        "destination_port": destination_port,
        "protocol": payload.get("proto"),
        "flow_id": str(payload.get("flow_id")) if payload.get("flow_id") is not None else None,
        "signature": str(signature)[:500] if signature else None,
        "signature_id": str(signature_id) if signature_id is not None else None,
        "category": str(category)[:200] if category else None,
        "description": "; ".join(details),
        "raw_payload": payload,
    }
