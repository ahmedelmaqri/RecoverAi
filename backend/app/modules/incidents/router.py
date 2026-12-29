"""API des alertes et incidents (cahier §8) : Admin et Operator."""
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import ResourceNotFoundException
from app.core.pagination import Page, PaginationParams
from app.core.permissions import require_operator_or_admin
from app.database import get_db
from app.database.models import Alert, Incident, User
from app.modules.incidents import lifecycle, service
from app.modules.incidents.schemas import (
    AlertResponse,
    CommentCreate,
    IncidentDetailResponse,
    IncidentEventResponse,
    IncidentResponse,
    IncidentUpdate,
    ResolveRequest,
)
from app.modules.remediation.service import cancel_waiting

router = APIRouter(tags=["Incidents"])

DbSession = Annotated[Session, Depends(get_db)]
MemberUser = Annotated[User, Depends(require_operator_or_admin)]


def _incident_response(incident: Incident) -> IncidentResponse:
    return IncidentResponse(
        id=incident.id,
        application_id=incident.application_id,
        application=incident.application.name,
        title=incident.title,
        status=incident.status,
        severity=incident.severity,
        detected_at=incident.detected_at,
        last_alert_at=incident.last_alert_at,
        resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
        alert_count=len(incident.alerts),
    )


def _detail(incident: Incident) -> IncidentDetailResponse:
    return IncidentDetailResponse(
        **_incident_response(incident).model_dump(),
        alerts=[AlertResponse.model_validate(a) for a in incident.alerts],
        events=[IncidentEventResponse.model_validate(e) for e in incident.events],
    )


def _get_incident(db: Session, incident_id: int) -> Incident:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise ResourceNotFoundException("Incident introuvable.")
    return incident


@router.get("/alerts", response_model=Page[AlertResponse], summary="Alertes détectées")
def list_alerts(
    _: MemberUser,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends()],
    container_id: Optional[int] = Query(None),
    incident_id: Optional[int] = Query(None),
    cpu_warnings: bool = Query(False, description="Avertissements CPU sans incident"),
    detector: Optional[str] = Query(None, description="rule ou zscore"),
) -> Page[AlertResponse]:
    stmt = select(Alert)
    if cpu_warnings:
        stmt = stmt.where(Alert.code == "cpu_percent", Alert.detector == "zscore", Alert.incident_id.is_(None))
    if container_id is not None:
        stmt = stmt.where(Alert.container_id == container_id)
    if incident_id is not None:
        stmt = stmt.where(Alert.incident_id == incident_id)
    if detector:
        stmt = stmt.where(Alert.detector == detector)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    alerts = db.execute(
        stmt.order_by(Alert.detected_at.desc(), Alert.id.desc()).limit(pagination.limit).offset(pagination.offset)
    ).scalars()
    return Page(
        items=[AlertResponse.model_validate(a) for a in alerts],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/incidents", response_model=Page[IncidentResponse], summary="Incidents")
def list_incidents(
    _: MemberUser,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends()],
    status_filter: Optional[str] = Query(None, alias="status", description="Filtrer par statut"),
    open_only: bool = Query(False, description="Seulement les incidents non résolus"),
) -> Page[IncidentResponse]:
    stmt = select(Incident)
    if status_filter:
        stmt = stmt.where(Incident.status == status_filter)
    if open_only:
        stmt = stmt.where(Incident.status.in_(lifecycle.OPEN_STATUSES))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    # Trier avant la pagination pour ne pas masquer une alerte critique plus ancienne.
    if open_only:
        stmt = stmt.order_by((Incident.severity == "critical").desc())
    incidents = db.execute(
        stmt.options(selectinload(Incident.application), selectinload(Incident.alerts))
        .order_by(Incident.detected_at.desc(), Incident.id.desc())
        .limit(pagination.limit)
        .offset(pagination.offset)
    ).scalars()
    return Page(
        items=[_incident_response(i) for i in incidents],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.get("/incidents/{incident_id}", response_model=IncidentDetailResponse, summary="Détail d'un incident")
def get_incident(incident_id: int, _: MemberUser, db: DbSession) -> IncidentDetailResponse:
    return _detail(_get_incident(db, incident_id))


@router.patch("/incidents/{incident_id}", response_model=IncidentDetailResponse, summary="Changer le statut")
def update_incident(incident_id: int, payload: IncidentUpdate, user: MemberUser, db: DbSession) -> IncidentDetailResponse:
    incident = _get_incident(db, incident_id)
    if incident.status == lifecycle.AWAITING_APPROVAL and payload.status == lifecycle.INVESTIGATING:
        # Un humain reprend l'incident : la demande en attente est annulée et l'incident revient en investigation.
        if cancel_waiting(db, incident, payload.comment or "incident repris par un utilisateur", user):
            return _detail(incident)
    return _detail(service.change_status(db, incident, payload.status, user, payload.comment))


@router.post(
    "/incidents/{incident_id}/comments",
    response_model=IncidentEventResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Commenter un incident",
)
def comment_incident(incident_id: int, payload: CommentCreate, user: MemberUser, db: DbSession) -> IncidentEventResponse:
    event = service.add_comment(db, _get_incident(db, incident_id), user, payload.comment)
    return IncidentEventResponse.model_validate(event)


@router.post("/incidents/{incident_id}/resolve", response_model=IncidentDetailResponse, summary="Résoudre un incident")
def resolve_incident(
    incident_id: int, payload: ResolveRequest, user: MemberUser, db: DbSession
) -> IncidentDetailResponse:
    incident = service.change_status(db, _get_incident(db, incident_id), lifecycle.RESOLVED, user, payload.comment)
    return _detail(incident)
