from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict


class MetricSampleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    collected_at: datetime
    status: str
    error: Optional[str] = None
    state: Optional[str] = None
    health: Optional[str] = None
    restart_count: Optional[int] = None
    exit_code: Optional[int] = None
    oom_killed: Optional[bool] = None
    cpu_percent: Optional[float] = None
    memory_usage_bytes: Optional[int] = None
    memory_limit_bytes: Optional[int] = None
    memory_percent: Optional[float] = None
    log_error_count: Optional[int] = None
    log_exception_count: Optional[int] = None
    log_connection_refused_count: Optional[int] = None
    log_timeout_count: Optional[int] = None


class HealthCheckResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    checked_at: datetime
    url: str
    success: bool
    status_code: Optional[int] = None
    latency_ms: Optional[float] = None
    error: Optional[str] = None
    dependencies: Optional[dict[str, Any]] = None


class ContainerOverview(BaseModel):
    maintenance: bool = False
    container_id: int
    name: str
    application: str
    application_id: int
    # collecting (aucune décision), learning (confiance faible) ou ready.
    baseline_state: str
    open_incident_ids: list[int]
    latest_sample: Optional[MetricSampleResponse] = None
    latest_health_check: Optional[HealthCheckResponse] = None


class ContainerMetrics(BaseModel):
    container_id: int
    samples: list[MetricSampleResponse]
    health_checks: list[HealthCheckResponse]
