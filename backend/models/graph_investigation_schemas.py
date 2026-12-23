
from typing import Optional
from pydantic import BaseModel, Field


class GraphNode(BaseModel):
    node_id: str
    labels: list[str] = Field(default_factory=list)
    name: str
    properties: dict = Field(default_factory=dict)


class GraphRelationship(BaseModel):
    source_node_id: str
    target_node_id: str
    relationship_type: str
    properties: dict = Field(default_factory=dict)


class AttackPath(BaseModel):
    path_id: str
    nodes: list[GraphNode] = Field(default_factory=list)
    relationships: list[GraphRelationship] = Field(default_factory=list)
    description: str
    confidence: str = "low"
    supporting_event_ids: list[str] = Field(default_factory=list)


class GraphInvestigationResponse(BaseModel):
    status: str = "success"
    source_ip: str
    investigation_depth: int = 1
    total_nodes: int = 0
    total_relationships: int = 0
    related_assets: list[GraphNode] = Field(default_factory=list)
    related_vulnerabilities: list[GraphNode] = Field(default_factory=list)
    related_threat_actors: list[GraphNode] = Field(default_factory=list)
    attack_paths: list[AttackPath] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    message: str = ""
    execution_time_ms: Optional[float] = None
