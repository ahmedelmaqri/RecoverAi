from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel

from app.database.models import ApplicationStatus


class ScanSummary(BaseModel):
    """Bilan d'un scan Docker."""
    applications_created: int = 0
    containers_created: int = 0
    containers_updated: int = 0
    containers_removed: int = 0
    skipped_excluded: int = 0
    skipped_standalone: int = 0


class EnvironmentRef(BaseModel):
    id: int
    name: str


class ContainerResponse(BaseModel):
    id: int
    application_id: int
    docker_id: str
    name: str
    image: str
    service_name: Optional[str] = None
    state: str
    health: Optional[str] = None
    restart_count: int
    ports: list[str]
    labels: dict[str, Any]
    last_seen_at: Optional[datetime] = None
    maintenance: bool
    is_monitored: bool
    is_remediation_allowed: bool
    is_chaos_target: bool


class ApplicationResponse(BaseModel):
    id: int
    name: str
    compose_project: Optional[str] = None
    status: ApplicationStatus
    environment: EnvironmentRef
    container_count: int
    created_at: datetime
    updated_at: datetime


class ApplicationDetailResponse(ApplicationResponse):
    containers: list[ContainerResponse]


class ValidationRequest(BaseModel):
    """Décision de l'Admin sur une application découverte."""
    decision: Literal["approve", "reject"]
    # Permet de corriger l'environnement proposé (production par défaut, le plus restrictif).
    environment_id: Optional[int] = None
    # Active le monitoring des conteneurs à l'approbation ; la remédiation reste toujours à autoriser à part.
    enable_monitoring: bool = True


class ContainerUpdate(BaseModel):
    """Autorisations par conteneur (Admin)."""
    maintenance: Optional[bool] = None
    is_monitored: Optional[bool] = None
    is_remediation_allowed: Optional[bool] = None
    is_chaos_target: Optional[bool] = None
