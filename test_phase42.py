print("STEP 1: Starting test")

from backend.graph.neo4j_client import neo4j_client

print("STEP 2: Connecting to Neo4j")

neo4j_client.connect()

print("STEP 3: Neo4j connected")

from backend.agentic.chronological_investigation import (
    investigate_chronologically,
)

print("STEP 4: Starting chronological investigation")

result = investigate_chronologically(
    source_ip="192.168.1.100",
    limit=200,
    depth=3,
    max_paths=50,
)

print("\nSTEP 5: Investigation completed")

print("\nSUMMARY:")
print(result["summary"])

print("\nTIMELINE:")
for event in result["timeline"]:
    print(event)

print("\nFINDINGS:")
for finding in result["findings"]:
    print(finding)

neo4j_client.close()