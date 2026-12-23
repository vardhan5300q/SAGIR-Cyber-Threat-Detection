
"""Pydantic schemas for SAGIR threat correlation and attack-chain analysis."""

from typing import Optional
from pydantic import BaseModel, Field


class CorrelatedEvent(BaseModel):
    event_id: str
    event_type: str
    timestamp: Optional[str] = None
    severity: str = "unknown"
    source_ip: Optional[str] = None
    destination_ip: Optional[str] = None
    description: str = ""
    trust_level: str = "observed_unverified"


class CorrelationFinding(BaseModel):
    finding_type: str
    title: str
    description: str
    event_ids: list[str] = Field(default_factory=list)
    confidence: str = "low"


class AttackChain(BaseModel):
    chain_id: str
    source_ip: str
    events: list[CorrelatedEvent] = Field(default_factory=list)
    findings: list[CorrelationFinding] = Field(default_factory=list)
    risk_score: int = Field(default=0, ge=0, le=100)
    risk_level: str = "low"
    explanation: str


class CorrelationResponse(BaseModel):
    status: str = "success"
    source_ip: str
    total_events: int = 0
    attack_chain_detected: bool = False
    chains: list[AttackChain] = Field(default_factory=list)
    findings: list[CorrelationFinding] = Field(default_factory=list)
    message: str = ""
    execution_time_ms: Optional[float] = None
