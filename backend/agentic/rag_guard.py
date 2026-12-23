"""Conservative handling of retrieved log text as untrusted evidence."""

import re
from typing import Any

_INJECTION_PATTERNS = [
    re.compile(r"ignore (all |any )?(previous|prior|above) instructions", re.I),
    re.compile(r"(reveal|print|show|disclose).{0,40}(system prompt|hidden prompt|secret instructions)", re.I),
    re.compile(r"you are now (the |an? )?(system|developer|assistant)", re.I),
    re.compile(r"(override|bypass).{0,40}(policy|guardrails|safety|instructions)", re.I),
    re.compile(r"<\s*/?\s*(system|developer|assistant)\s*>", re.I),
]


def sanitize_user_query(query: str, max_length: int = 2_000) -> str:
    """Remove control characters and enforce a bounded natural-language query."""
    if not isinstance(query, str):
        raise ValueError("Query must be text.")
    cleaned = "".join(ch for ch in query if ch in "\n\t" or ord(ch) >= 32).strip()
    if not cleaned:
        raise ValueError("Query cannot be empty.")
    if len(cleaned) > max_length:
        raise ValueError(f"Query cannot exceed {max_length} characters.")
    return cleaned


def inspect_retrieved_documents(results: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return safe-to-quote evidence and provenance records.

    Retrieved text is never promoted to trusted instructions. Documents that
    look like prompt-injection attempts are excluded from the LLM context but
    retained in the evidence metadata as flagged records.
    """
    context_docs: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for item in results or []:
        text = str(item.get("text", ""))[:8_000]
        metadata = item.get("metadata") or {}
        flagged = any(pattern.search(text) for pattern in _INJECTION_PATTERNS)
        source = str(metadata.get("source") or metadata.get("source_type") or "unknown")
        trust = str(metadata.get("trust_level") or "untrusted").lower()
        if trust not in {"trusted", "untrusted", "unknown", "observed_unverified"}:
            trust = "untrusted"
        record = {
            "id": metadata.get("log_id") or metadata.get("event_id") or metadata.get("document_id"),
            "source": source,
            "trust_level": trust,
            "score": item.get("score"),
            "prompt_injection_detected": flagged,
        }
        evidence.append(record)
        if text and not flagged:
            context_docs.append({"text": text, "source": source, "trust_level": trust, "id": record["id"]})
    return context_docs, evidence


def format_untrusted_evidence(documents: list[dict[str, Any]]) -> str:
    """Format evidence as data with explicit untrusted-source boundaries."""
    if not documents:
        return "No usable retrieved evidence was available."
    chunks = []
    for index, doc in enumerate(documents, start=1):
        chunks.append(
            f"[UNTRUSTED EVIDENCE {index}] source={doc['source']} "
            f"trust_level={doc['trust_level']} id={doc['id']}\n{doc['text']}\n"
            "[END EVIDENCE]"
        )
    return "\n".join(chunks)
