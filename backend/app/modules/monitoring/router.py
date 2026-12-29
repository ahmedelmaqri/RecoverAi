from datetime import datetime, timedelta, timezone
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import ResourceNotFoundException
from app.core.permissions import require_admin, require_operator_or_admin
from app.database import get_db
from app.database.models import Alert, Container, HealthCheckResult, Incident, MetricSample, User
from app.integrations.docker import ContainerNotFoundError, DockerGateway, DockerUnavailableError, get_docker_gateway
from app.modules.incidents.lifecycle import OPEN_STATUSES
from app.modules.monitoring.logs import ContainerLogs, parse_tail
from app.modules.detection import zscore
from app.modules.monitoring.collector import monitored_containers
from app.modules.monitoring.schemas import (
    ContainerMetrics,
    ContainerOverview,
    HealthCheckResponse,
    MetricSampleResponse,
)

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])

DbSession = Annotated[Session, Depends(get_db)]
MemberUser = Annotated[User, Depends(require_operator_or_admin)]


def _latest(db: Session, model, container: Container, column):
    return db.execute(
        select(model).where(model.current_for(container)).order_by(column.desc()).limit(1)
    ).scalar_one_or_none()


def _baseline_state(db: Session, container: Container) -> str:
    settings = get_settings()
    count = db.execute(
        select(func.count()).select_from(MetricSample).where(MetricSample.current_for(container))
    ).scalar_one()
    # Les m dernières mesures sont celles qu'on teste, pas la référence.
    size = max(0, count - settings.zscore_m)
    return zscore.baseline_state(size, settings.baseline_min_samples, settings.baseline_ready_samples)


@router.get("/overview", response_model=list[ContainerOverview], summary="Dernière mesure de chaque conteneur surveillé")
def overview(_: MemberUser, db: DbSession) -> list[ContainerOverview]:
    # Une alerte rattachée établit le lien. Un incident voisin ne suffit pas.
    links = (
        select(Alert.container_id, Incident.id)
        .join(Incident, Incident.id == Alert.incident_id)
        .join(Container, Container.id == Alert.container_id)
        .where(Incident.status.in_(OPEN_STATUSES), Container.application_id == Incident.application_id)
        .distinct().order_by(Incident.id.desc())
    )
    open_ids: dict[int, list[int]] = {}
    for container_id, incident_id in db.execute(links):
        open_ids.setdefault(container_id, []).append(incident_id)
    result = []
    for container in monitored_containers(db):
        sample = _latest(db, MetricSample, container, MetricSample.collected_at)
        check = _latest(db, HealthCheckResult, container, HealthCheckResult.checked_at)
        result.append(
            ContainerOverview(
                container_id=container.id,
                maintenance=container.maintenance,
                name=container.name,
                application=container.application.name,
                application_id=container.application_id,
                open_incident_ids=open_ids.get(container.id, []),
                baseline_state=_baseline_state(db, container),
                latest_sample=MetricSampleResponse.model_validate(sample) if sample else None,
                latest_health_check=HealthCheckResponse.model_validate(check) if check else None,
            )
        )
    return result


@router.get(
    "/containers/{container_id}/metrics",
    response_model=ContainerMetrics,
    summary="Historique des mesures d'un conteneur",
)
def container_metrics(
    container_id: int,
    _: MemberUser,
    db: DbSession,
    minutes: Annotated[int, Query(ge=1, le=7 * 24 * 60)] = 60,
    limit: Annotated[int, Query(ge=1, le=5000)] = 1000,
    until: Annotated[Optional[datetime], Query(description="Fin de la période (maintenant par défaut)")] = None,
) -> ContainerMetrics:
    container = db.execute(
        select(Container).options(selectinload(Container.application)).where(Container.id == container_id)
    ).scalar_one_or_none()
    if container is None:
        raise ResourceNotFoundException("Conteneur introuvable.")

    end = until or datetime.now(timezone.utc)
    since = end - timedelta(minutes=minutes)
    samples = db.execute(
        select(MetricSample)
        .where(MetricSample.container_id == container_id, MetricSample.collected_at.between(since, end))
        .order_by(MetricSample.collected_at.desc())
        .limit(limit)
    ).scalars().all()
    checks = db.execute(
        select(HealthCheckResult)
        .where(HealthCheckResult.container_id == container_id, HealthCheckResult.checked_at.between(since, end))
        .order_by(HealthCheckResult.checked_at.desc())
        .limit(limit)
    ).scalars().all()
    return ContainerMetrics(
        container_id=container_id,
        samples=[MetricSampleResponse.model_validate(s) for s in reversed(samples)],
        health_checks=[HealthCheckResponse.model_validate(c) for c in reversed(checks)],
    )


@router.get("/containers/{container_id}/logs", summary="Dernières lignes Docker d’un conteneur surveillé")
def container_logs(
    container_id: int,
    _: Annotated[User, Depends(require_admin)],
    db: DbSession,
    gateway: Annotated[DockerGateway, Depends(get_docker_gateway)],
    response: Response,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> ContainerLogs:
    eligible = monitored_containers(db, container_id)
    if not eligible:
        raise ResourceNotFoundException("Conteneur non surveillé ou introuvable.")
    container = eligible[0]
    if (container.application.compose_project == get_settings().recoverai_compose_project
            or container.labels.get("recoverai.ignore", "").strip().lower() == "true"):
        raise ResourceNotFoundException("Conteneur exclu de la surveillance.")
    try:
        raw = gateway.tail_logs(container.docker_id, limit)
    except ContainerNotFoundError:
        raise ResourceNotFoundException("Conteneur absent de Docker.") from None
    except DockerUnavailableError:
        raise HTTPException(status_code=503, detail="Lecture des logs Docker indisponible.") from None
    response.headers["Cache-Control"] = "no-store"
    return ContainerLogs(container_id=container.id, fetched_at=datetime.now(timezone.utc), lines=parse_tail(raw, limit))
