from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

PolicyDecision = Literal["automatic", "approval", "admin_approval"]


class RemediationPolicy(BaseModel):
    """Décision appliquée selon le niveau de risque de l'action (cahier §5.2)."""
    low_risk: PolicyDecision
    high_risk: PolicyDecision


class EnvironmentResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    is_production: bool
    auto_remediate_low_risk: bool
    policy: RemediationPolicy
    created_at: datetime
    updated_at: datetime


class EnvironmentUpdate(BaseModel):
    """Champs modifiables par un Admin. Le nom et is_production sont fixés par les seeds."""
    description: Optional[str] = Field(None, max_length=255)
    auto_remediate_low_risk: Optional[bool] = None
