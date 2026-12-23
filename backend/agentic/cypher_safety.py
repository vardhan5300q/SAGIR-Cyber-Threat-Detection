"""Safety checks for LLM-generated Cypher queries.

Only single-statement, read-only MATCH queries are accepted. This is a
conservative allow-list, not a substitute for Neo4j least-privilege credentials.
"""

import re

MAX_QUERY_LENGTH = 10_000
MAX_RESULT_LIMIT = 50

_WRITE_OR_ADMIN_KEYWORDS = {
    "CREATE", "MERGE", "DELETE", "DETACH", "SET", "REMOVE", "DROP",
    "ALTER", "RENAME", "GRANT", "DENY", "REVOKE", "START", "STOP",
    "TERMINATE", "LOAD", "FOREACH", "CALL", "USE",
}


def clean_generated_cypher(value: str) -> str:
    """Remove common Markdown fences without changing query semantics."""
    if not isinstance(value, str):
        raise ValueError("The generated Cypher must be text.")
    query = value.strip()
    query = re.sub(r"^```(?:cypher|\w+)?\s*", "", query, flags=re.IGNORECASE)
    query = re.sub(r"\s*```$", "", query)
    return query.strip()


def _mask_strings_and_comments(query: str) -> str:
    """Mask literals/comments so keywords inside them are not treated as clauses."""
    masked = re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"", " STRING ", query)
    masked = re.sub(r"//[^\n]*|/\*.*?\*/", " ", masked, flags=re.DOTALL)
    return masked


def validate_read_only_cypher(value: str, max_limit: int = MAX_RESULT_LIMIT) -> str:
    """Return normalized safe Cypher or raise ValueError.

    Deliberately rejects CALL/procedures and all write/admin clauses. A valid
    query must begin with MATCH/OPTIONAL MATCH, contain RETURN, and be one
    statement. The caller must execute it through a read transaction.
    """
    query = clean_generated_cypher(value)
    if not query:
        raise ValueError("The model returned an empty Cypher query.")
    if len(query) > MAX_QUERY_LENGTH:
        raise ValueError("The generated Cypher query is too long.")

    # Permit one optional trailing semicolon, but no chained statements.
    query = query.rstrip()
    if query.endswith(";"):
        query = query[:-1].rstrip()
    if ";" in query:
        raise ValueError("Multiple Cypher statements are not allowed.")

    masked = _mask_strings_and_comments(query)
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", masked.upper())
    if any(token in _WRITE_OR_ADMIN_KEYWORDS for token in tokens):
        blocked = sorted(set(tokens).intersection(_WRITE_OR_ADMIN_KEYWORDS))
        raise ValueError(f"Write or administrative Cypher is blocked: {', '.join(blocked)}.")

    if not re.match(r"^\s*(?:OPTIONAL\s+)?MATCH\b", masked, flags=re.IGNORECASE):
        raise ValueError("Only read-only MATCH queries are accepted.")
    if "RETURN" not in tokens:
        raise ValueError("Read-only Cypher must include RETURN.")

    limit_matches = re.findall(r"\bLIMIT\s+(\d+)\b", masked, flags=re.IGNORECASE)
    if any(int(limit) > max_limit for limit in limit_matches):
        raise ValueError(f"Query LIMIT cannot exceed {max_limit} rows.")
    if not limit_matches:
        query = f"{query}\nLIMIT {max_limit}"
    return query
