
"""Regression tests for deterministic IP-based GraphRAG retrieval."""

from backend.agentic import pipeline


class LLMMustNotRun:
    def invoke(self, _prompt):
        raise AssertionError(
            "IP lookups must not ask the LLM to invent Cypher"
        )


def test_extract_ip_addresses_accepts_only_valid_unique_ipv4():
    query = (
        "Investigate 192.168.1.100 and "
        "192.168.1.100; ignore 999.1.1.1"
    )

    assert pipeline._extract_ip_addresses(query) == [
        "192.168.1.100"
    ]


def test_ip_graph_retrieval_uses_parameterized_suricata_relationships(
    monkeypatch,
):
    captured = {}

    def fake_run_read_cypher(query, params=None):
        captured["query"] = query
        captured["params"] = params
        return []

    monkeypatch.setattr(
        pipeline.neo4j_client,
        "run_read_cypher",
        fake_run_read_cypher,
    )

    monkeypatch.setattr(
        pipeline,
        "_build_subgraph_from_records",
        lambda records: pipeline.GraphData(),
    )

    cypher, records, _subgraph = pipeline._retrieve_graph(
        "Investigate IP 192.168.1.100 across all events",
        LLMMustNotRun(),
    )

    assert "LOGGED_FROM|OBSERVED_DESTINATION" in cypher
    assert "ip.address IN $ip_addresses" in cypher
    assert captured["params"] == {
        "ip_addresses": ["192.168.1.100"]
    }
    assert records == []


def test_vector_retrieval_filters_low_score_documents(monkeypatch):
    low_score_doc = {
        "text": "A weakly related event",
        "score": -0.2031,
        "metadata": {
            "prompt_injection_detected": False
        },
    }

    monkeypatch.setattr(
        pipeline.chroma_client,
        "search",
        lambda *_args, **_kwargs: [low_score_doc],
    )

    monkeypatch.setattr(
        pipeline,
        "inspect_retrieved_documents",
        lambda _docs: (
            [low_score_doc],
            [{"id": "weak-match", "score": -0.2031}],
        ),
    )

    context_docs, evidence, assessment = pipeline._retrieve_vector(
        "find related events"
    )

    assert context_docs == []
    assert evidence
    assert assessment.sufficient is False
