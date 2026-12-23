from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class AlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    container_id: int
    incident_id: Optional[int] = None
    detected_at: datetime
    detector: str
    code: str
    severity: str
    message: str
    observed_value: Optional[float] = None
    zscore: Optional[float] = None
    baseline_state: Optional[str] = None
    low_confidence: bool
    evidence: Optional[dict[str, Any]] = None


class IncidentEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    kind: str
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    comment: Optional[str] = None
    user_id: Optional[int] = None
    user_name: Optional[str] = None
    alert_id: Optional[int] = None


class IncidentResponse(BaseModel):
    id: int
    application_id: int
    application: str
    title: str
    status: str
    severity: str
    detected_at: datetime
    last_alert_at: datetime
    resolved_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    alert_count: int


class IncidentDetailResponse(IncidentResponse):
    alerts: list[AlertResponse]
    events: list[IncidentEventResponse]


class IncidentUpdate(BaseModel):
    status: str = Field(..., max_length=32)
    comment: Optional[str] = Field(None, max_length=2000)


class CommentCreate(BaseModel):
    comment: str = Field(..., min_length=1, max_length=2000)


class ResolveRequest(BaseModel):
    comment: Optional[str] = Field(None, max_length=2000)
