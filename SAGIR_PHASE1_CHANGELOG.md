# SAGIR Phase 1 – Security and Data Integrity Changes

This patch is a first hardening pass over the supplied Vanguard source snapshot. It is not the complete SAGIR implementation.

## Changed files

- `backend/agentic/chain.py` – removed `GraphCypherQAChain` and `Neo4jGraph` execution coupling. The module now initializes an LLM only.
- `backend/agentic/cypher_safety.py` – new conservative validator for single-statement read-only Cypher. It blocks write/admin clauses, procedure calls, multiple statements, and limits over 50 rows.
- `backend/agentic/rag_guard.py` – new user-query sanitization, retrieved-document prompt-injection checks, provenance handling, and explicit untrusted-evidence formatting.
- `backend/agentic/pipeline.py` – generation and execution are separated; Cypher is validated and executed using a Neo4j read transaction. Retrieved content is not inserted into the Cypher-generation prompt. Vector retrieval failure no longer prevents graph-only investigation.
- `backend/agentic/prompts.py` – removed the graph-isolation write example and made the query-generation rules read-only.
- `backend/graph/neo4j_client.py` – added `run_read_cypher`.
- `backend/graph/queries.py` – log entries use `MERGE` by event ID rather than unconditional `CREATE`.
- `backend/ingestion/loader.py` – adds source and trust metadata for synthetic log embeddings.
- `backend/routes/ingest.py` – mock ingestion no longer clears Neo4j or ChromaDB. It is described as demo-data ingestion.
- `backend/routes/pipeline.py` – webhook ingestion now uses the ontology relationship names (`LOGGED_FROM`, `HAS_LOG`, `TARGETS`, `USES_IP`, `AFFECTS`, `EXPLOITS`) and stores source provenance in ChromaDB.
- `backend/vectorstore/chroma_client.py` – uses `upsert`, checks connection state, and safely handles empty collections during search.
- `backend/models/schemas.py` – query response includes evidence provenance; query length is bounded.
- `backend/requirements.txt` – removed LangChain integrations no longer referenced by the supplied backend source.
- `backend/tests/test_cypher_safety.py` – added standard-library unit tests.

## Verification performed

- `python -m unittest backend.tests.test_cypher_safety -v` – 7 tests passed.
- `python -m compileall -q backend` – passed.

## Important limitations

- This was tested with unit tests and Python compilation only. It was not run against a live Neo4j, ChromaDB, Ollama, or Gemini instance.
- The Cypher validator is deliberately conservative, but it is not a full Cypher parser. Keep the Neo4j application account least-privileged and do not expose the database publicly.
- Prompt-injection detection uses heuristic patterns. It is a defensive filter, not a guarantee that all malicious instructions will be detected. Retrieved logs remain untrusted.
- `observed_unverified` is a provenance label, not a cryptographic trust guarantee.
- Authentication/authorization and per-user access control are not implemented in this phase.
- Suricata ingestion, system log collection, Adaptive RAG routing, richer graph correlation, attack-sequence detection, firewall actions, human approval workflows, response verification, and evaluation are not yet implemented.
- Existing mock logs and simulator files are retained for explicitly labelled demo/testing use; they were not deleted because the frontend and demonstration workflows may depend on them.

## Suggested next phase

Implement a normalized event schema and a dedicated Suricata EVE JSON ingestion adapter, then test it with a controlled local lab. After that, implement adaptive retrieval and multi-event correlation before building approval-gated response actions.
