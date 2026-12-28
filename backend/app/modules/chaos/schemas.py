from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class ScenarioResponse(BaseModel):
    id: int
    code: str
    label: str
    name: str
    description: str
    target_service: str
    method: str
    min_duration_seconds: float
    max_duration_seconds: float
    parameter_bounds: dict[str, Any]


class RunCreate(BaseModel):
    scenario_code: str = Field(..., min_length=1, max_length=50)
    # Par défaut : la cible autorisée du service visé par le scénario.
    container_id: Optional[int] = None
    # Graine du tirage de la durée et de l'intensité (reproductibilité).
    seed: Optional[int] = Field(None, ge=0, lt=2**31)


class RunResponse(BaseModel):
    id: int
    scenario_code: str
    label: str
    container_id: int
    container_name: str
    campaign: Optional[str] = None
    status: str
    seed: int
    duration_seconds: float
    parameters: dict[str, Any]
    created_at: datetime
    fault_started_at: Optional[datetime] = None
    fault_ended_at: Optional[datetime] = None
    recovered_at: Optional[datetime] = None
    error: Optional[str] = None
