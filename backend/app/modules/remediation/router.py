"""API du diagnostic, des recommandations, des approbations et des remédiations (cahier §8).

Demander : Admin et Operator. Approuver ou refuser : Admin seulement. Aucune
action Docker n'a lieu dans une requête HTTP : tout passe par le worker.
"""
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ResourceNotFoundException
from app.core.pagination import Page, PaginationParams
from app.core.permissions import require_admin, require_operator_or_admin
from app.database import get_db
from app.database.models import Approval, Container, Incident, RemediationExecution, User
from app.integrations.docker import DockerGateway, get_docker_gateway
from app.modules.diagnosis.service import latest_diagnosis
from app.modules.remediation import service
from app.modules.remediation.schemas import (
    ApprovalResponse,
    ApproveRequest,
    DiagnosisResponse,
    RecommendationResponse,
    RejectRequest,
    RemediationCreate,
    RemediationResponse,
    VerificationResponse,
)

router = APIRouter(tags=["Remédiation"])

DbSession = Annotated[Session, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_admin)]
MemberUser = Annotated[User, Depends(require_operator_or_admin)]
Gateway = Annotated[DockerGateway, Depends(get_docker_gateway)]


def dispatch_to_remediation_worker(execution_id: int) -> None:
    from app.workers.celery_app import celery_app

    # Passé ce délai, expire_stale annule la demande : la tâche ne doit plus s'exécuter.
    celery_app.send_task(
        "recoverai.remediation_execute",
        args=[execution_id],
        queue="remediation",
        expires=get_settings().remediation_stale_seconds,
    )


def get_remediation_dispatcher() -> service.Dispatcher:
    """Dépendance remplacée dans les tests (aucun broker nécessaire)."""
    return dispatch_to_remediation_worker


Dispatch = Annotated[service.Dispatcher, Depends(get_remediation_dispatcher)]


def _incident(db: Session, incident_id: int) -> Incident:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise ResourceNotFoundException("Incident introuvable.")
    return incident


def remediation_response(execution: RemediationExecution) -> RemediationResponse:
    delay = None
    if execution.recovered_at is not None:
        delay = round(
            (service._utc(execution.recovered_at) - service._utc(execution.incident.detected_at)).total_seconds(), 1
        )
    return RemediationResponse(
        id=execution.id,
        incident_id=execution.incident_id,
        action_code=execution.action.code,
        action_name=execution.action.name,
        container_id=execution.container_id,
        container_name=execution.container.name,
        status=execution.status,
        risk_level=execution.risk_level,
        origin=execution.origin,
        requested_by_id=execution.requested_by_id,
        requested_at=execution.requested_at,
        approved_at=execution.approved_at,
        started_at=execution.started_at,
        executed_at=execution.executed_at,
        recovered_at=execution.recovered_at,
        finished_at=execution.finished_at,
        seconds_since_detection=delay,
        attempts=execution.attempts,
        logs=execution.logs or [],
        error=execution.error,
        approval_id=execution.approval.id if execution.approval else None,
        verification=VerificationResponse.model_validate(execution.verification) if execution.verification else None,
    )


def _approval_response(db: Session, approval: Approval) -> ApprovalResponse:
    execution = approval.execution
    diagnosis = latest_diagnosis(db, execution.incident_id)
    return ApprovalResponse(
        id=approval.id,
        status=approval.status,
        created_at=approval.created_at,
        decided_at=approval.decided_at,
        decided_by_id=approval.decided_by_id,
        comment=approval.comment,
        cause=diagnosis.cause if diagnosis else None,
        cause_score=diagnosis.score if diagnosis else None,
        incident_title=execution.incident.title,
        environment=execution.incident.application.environment.name,
        remediation=remediation_response(execution),
    )


def _page(db: Session, stmt, order, pagination: PaginationParams, convert) -> Page:
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(order).limit(pagination.limit).offset(pagination.offset)).scalars()
    return Page(items=[convert(r) for r in rows], total=total, limit=pagination.limit, offset=pagination.offset)


# --- diagnostic et recommandations ------------------------------------------------------


@router.get("/incidents/{incident_id}/diagnosis", response_model=DiagnosisResponse, summary="Diagnostic d'un incident")
def get_diagnosis(incident_id: int, _: MemberUser, db: DbSession) -> DiagnosisResponse:
    diagnosis = latest_diagnosis(db, _incident(db, incident_id).id)
    if diagnosis is None:
        raise ResourceNotFoundException("Cet incident n'a pas encore de diagnostic.")
    return DiagnosisResponse.model_validate(diagnosis)


@router.get(
    "/incidents/{incident_id}/recommendations",
    response_model=list[RecommendationResponse],
    summary="Actions du catalogue adaptées à la cause probable, classées",
)
def get_recommendations(
    incident_id: int, _: MemberUser, db: DbSession, gateway: Gateway
) -> list[RecommendationResponse]:
    incident = _incident(db, incident_id)
    diagnosis = latest_diagnosis(db, incident.id)
    return [
        RecommendationResponse(
            action_code=r.spec.code,
            name=r.spec.name,
            description=r.spec.description,
            container_id=r.container.id,
            container_name=r.container.name,
            reason=r.reason,
            risk_level=r.risk_level,
            compatibility=r.compatibility,
            success_rate=r.success_rate,
            past_executions=r.past_executions,
            requires_approval=r.requires_approval,
            available=not r.blocked_by,
            blocked_by=r.blocked_by,
        )
        for r in service.recommend(db, incident, diagnosis.cause if diagnosis else None, gateway)
    ]


# --- remédiations -----------------------------------------------------------------------


@router.post(
    "/remediations",
    response_model=RemediationResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Demander une action du catalogue",
)
def create_remediation(
    payload: RemediationCreate, user: MemberUser, db: DbSession, gateway: Gateway, dispatch: Dispatch
) -> RemediationResponse:
    container = db.get(Container, payload.container_id)
    if container is None:
        raise ResourceNotFoundException("Conteneur introuvable.")
    execution = service.request_remediation(
        db, _incident(db, payload.incident_id), payload.action_code, container, gateway, dispatch, user
    )
    return remediation_response(execution)


@router.get("/remediations", response_model=Page[RemediationResponse], summary="Historique des remédiations")
def list_remediations(
    _: MemberUser,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends()],
    incident_id: Optional[int] = Query(None),
) -> Page[RemediationResponse]:
    stmt = select(RemediationExecution)
    if incident_id is not None:
        stmt = stmt.where(RemediationExecution.incident_id == incident_id)
    return _page(db, stmt, RemediationExecution.id.desc(), pagination, remediation_response)


@router.get("/remediations/{execution_id}", response_model=RemediationResponse, summary="Suivre une remédiation")
def get_remediation(execution_id: int, _: MemberUser, db: DbSession) -> RemediationResponse:
    return remediation_response(service.get_execution(db, execution_id))


# --- approbations -----------------------------------------------------------------------


@router.get("/approvals", response_model=Page[ApprovalResponse], summary="Demandes d'approbation")
def list_approvals(
    _: AdminUser,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends()],
    status_filter: Optional[str] = Query(None, alias="status", description="PENDING, APPROVED, REJECTED, CANCELLED"),
) -> Page[ApprovalResponse]:
    stmt = select(Approval)
    if status_filter:
        stmt = stmt.where(Approval.status == status_filter)
    return _page(db, stmt, Approval.id.desc(), pagination, lambda a: _approval_response(db, a))


@router.post("/approvals/{approval_id}/approve", response_model=ApprovalResponse, summary="Approuver une remédiation")
def approve(
    approval_id: int, payload: ApproveRequest, admin: AdminUser, db: DbSession, gateway: Gateway, dispatch: Dispatch
) -> ApprovalResponse:
    execution = service.approve(db, approval_id, admin, payload.comment, gateway, dispatch)
    return _approval_response(db, execution.approval)


@router.post("/approvals/{approval_id}/reject", response_model=ApprovalResponse, summary="Refuser une remédiation")
def reject(approval_id: int, payload: RejectRequest, admin: AdminUser, db: DbSession) -> ApprovalResponse:
    execution = service.reject(db, approval_id, admin, payload.comment)
    return _approval_response(db, execution.approval)
