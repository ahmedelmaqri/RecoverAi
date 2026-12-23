from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class DiagnosisResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    id: int
    incident_id: int
    created_at: datetime
    cause: Optional[str] = None
    # Score indicatif du modèle, non calibré : ce n'est pas une probabilité.
    score: Optional[float] = None
    uncertain: bool
    message: str
    alternatives: list[Any]
    evidence: dict[str, Any]
    top_features: list[Any]
    model_version: Optional[str] = None


class RecommendationResponse(BaseModel):
    action_code: str
    name: str
    description: str
    container_id: int
    container_name: str
    reason: str
    risk_level: str
    compatibility: float
    success_rate: Optional[float] = None
    past_executions: int
    requires_approval: bool
    available: bool
    blocked_by: list[str]


class RemediationCreate(BaseModel):
    incident_id: int
    action_code: str = Field(..., max_length=50)
    container_id: int


class ApproveRequest(BaseModel):
    comment: Optional[str] = Field(None, max_length=2000)


class RejectRequest(BaseModel):
    comment: str = Field(..., min_length=3, max_length=2000, description="Motif du refus")


class VerificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    started_at: datetime
    finished_at: datetime
    recovered: bool
    checks: list[Any]


class RemediationResponse(BaseModel):
    id: int
    incident_id: int
    action_code: str
    action_name: str
    container_id: int
    container_name: str
    status: str
    risk_level: str
    origin: str
    requested_by_id: Optional[int] = None
    requested_at: datetime
    approved_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    executed_at: Optional[datetime] = None
    recovered_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    seconds_since_detection: Optional[float] = None
    attempts: int
    logs: list[Any]
    error: Optional[str] = None
    approval_id: Optional[int] = None
    verification: Optional[VerificationResponse] = None


class ApprovalResponse(BaseModel):
    id: int
    status: str
    created_at: datetime
    decided_at: Optional[datetime] = None
    decided_by_id: Optional[int] = None
    comment: Optional[str] = None
    # Ce qu'il faut pour décider : la cause et ce qui serait exécuté.
    cause: Optional[str] = None
    cause_score: Optional[float] = None
    incident_title: str
    environment: str
    remediation: RemediationResponse
