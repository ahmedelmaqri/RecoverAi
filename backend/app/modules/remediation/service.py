"""Recommandations, politique de risque et approbations (cahier §5.8, §5.9).

Proposition → préconditions → risque → politique de l'environnement → exécution
automatique ou approbation d'un Admin → worker (voir executor.py), qui revérifie
les préconditions juste avant d'agir. Une approbation ne contourne jamais une
précondition.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    ConflictException,
    PreconditionFailedException,
    ResourceNotFoundException,
)
from app.database.models import (
    Alert,
    ApplicationStatus,
    Approval,
    Container,
    Diagnosis,
    HealthCheckResult,
    Incident,
    IncidentEvent,
    RemediationAction,
    RemediationExecution,
    User,
)
from app.integrations.docker import ContainerNotFoundError, DockerGateway, DockerUnavailableError
from app.integrations.docker.remediation import refusal_reason
from app.modules.audit import service as audit
from app.modules.detection.rules import REPEATED_FAILURE
from app.modules.environments.service import policy_for
from app.modules.incidents import lifecycle
from app.modules.incidents.service import change_status
from app.modules.monitoring.endpoints import HEALTHCHECK_URL_LABEL
from app.modules.remediation import catalog, stops
from app.modules.remediation import statuses as S

logger = logging.getLogger("recoverai.remediation")

Dispatcher = Callable[[int], None]
PENDING, APPROVED, REJECTED, CANCELLED = "PENDING", "APPROVED", "REJECTED", "CANCELLED"
RISK_ORDER = {catalog.LOW: 0, catalog.HIGH: 1}
RISK_LABELS = {catalog.LOW: "faible", catalog.HIGH: "élevé"}
SIGTERM_WARNING = (
    "Arrêt potentiellement volontaire (code 143, SIGTERM). "
    "Vérifiez qu’aucune maintenance n’est en cours avant d’approuver le démarrage."
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def get_execution(db: Session, execution_id: int) -> RemediationExecution:
    execution = db.get(RemediationExecution, execution_id)
    if execution is None:
        raise ResourceNotFoundException("Remédiation introuvable.")
    return execution


# --- préconditions --------------------------------------------------------------------


def check_preconditions(
    db: Session,
    incident: Incident,
    spec: catalog.ActionSpec,
    container: Container,
    gateway: DockerGateway,
    execution_id: Optional[int] = None,
    *,
    stop_alert_id: Optional[int] = None,
    automatic: bool = False,
) -> list[str]:
    """Raisons qui interdisent l'action maintenant (liste vide : autorisée).

    Relue dans Docker, pas seulement en base. Appelée à la demande, à
    l'approbation, puis par le worker juste avant l'action.
    """
    problems: list[str] = []
    application = container.application
    if container.application_id != incident.application_id:
        problems.append("le conteneur n'appartient pas à l'application de l'incident")
    if application.status != ApplicationStatus.VALIDATED:
        problems.append("l'application n'est pas validée par un Admin")
    if container.maintenance:
        problems.append("le conteneur est en maintenance")
    if not container.is_monitored:
        problems.append("le conteneur n'est pas surveillé")
    if not container.is_remediation_allowed:
        problems.append("la remédiation n'est pas autorisée sur ce conteneur")
    if incident.status not in lifecycle.OPEN_STATUSES:
        problems.append(f"l'incident n'est plus ouvert ({incident.status})")

    # Une seule remédiation à la fois par application.
    other = db.execute(
        select(RemediationExecution.id)
        .join(RemediationExecution.incident)
        .where(
            Incident.application_id == incident.application_id,
            RemediationExecution.status.in_(S.ACTIVE),
            RemediationExecution.finished_at.is_(None),
            RemediationExecution.id != (execution_id or 0),
        )
        .limit(1)
    ).scalar_one_or_none()
    if other is not None:
        problems.append(f"la remédiation {other} est déjà en cours sur cette application")

    if execution_id is not None:
        execution = get_execution(db, execution_id)
        stop_alert_id = stops.source_id(execution)
        automatic = execution.origin == S.ORIGIN_POLICY
    if automatic and stops.repeated(incident, container):
        problems.append("panne répétitive détectée, intervention manuelle nécessaire")
    if stop_alert_id is not None:
        # Un nouvel arrêt peut aussi appartenir à un autre incident de la même application.
        alert = db.scalar(select(Alert).where(
            Alert.container_id == container.id, Alert.detector == "rule", Alert.code.in_(stops.EXIT_CODES)
        ).order_by(Alert.detected_at.desc(), Alert.id.desc()).limit(1))
        if (not alert or alert.id != stop_alert_id or alert.incident_id != incident.id
                or (alert.evidence or {}).get("stopped_docker_id") != container.docker_id
                or not application.environment.is_production or spec.code != catalog.START):
            problems.append("la cible ou l’arrêt Docker a changé depuis la détection")

    try:
        live = gateway.inspect_container(container.docker_id)
    except ContainerNotFoundError:
        problems.append("le conteneur n'existe plus dans Docker")
    except DockerUnavailableError:
        problems.append("Docker est injoignable")
    else:
        reason = refusal_reason(live.labels, application.compose_project or "")
        if reason:
            problems.append(reason)
        if live.state not in spec.allowed_states or (stop_alert_id is not None and live.state != "exited"):
            problems.append(f"le conteneur est « {live.state} », attendu {' ou '.join(spec.allowed_states)}")
    return problems


# --- recommandations ------------------------------------------------------------------


@dataclass
class Recommendation:
    spec: catalog.ActionSpec
    container: Container
    compatibility: float
    reason: str
    risk_level: str
    success_rate: Optional[float]
    past_executions: int
    blocked_by: list[str]
    requires_approval: bool


def _success_rate(db: Session, code: str, container_id: int) -> tuple[Optional[float], int]:
    """Taux de réussite passé de l'action sur cette cible (None si jamais tentée)."""
    rows = db.execute(
        select(RemediationExecution.status, func.count())
        .join(RemediationExecution.action)
        .where(
            RemediationAction.code == code,
            RemediationExecution.container_id == container_id,
            RemediationExecution.status.in_((S.SERVICE_RECOVERED, S.RECOVERY_FAILED, S.EXECUTION_FAILED)),
        )
        .group_by(RemediationExecution.status)
    ).all()
    total = sum(count for _, count in rows)
    if not total:
        return None, 0
    return round(sum(count for status, count in rows if status == S.SERVICE_RECOVERED) / total, 3), total


def requires_approval(incident: Incident, risk_level: str) -> bool:
    policy = policy_for(incident.application.environment)
    return (policy.low_risk if risk_level == catalog.LOW else policy.high_risk) != "automatic"


def _approval_warning(incident: Incident, action_code: str, container: Container) -> Optional[str]:
    if action_code == catalog.START and incident.application.environment.is_production:
        alert = stops.latest_exit(incident, container)
        if alert and alert.observed_value == 143:
            return SIGTERM_WARNING
        if alert and alert.observed_value in (0, None):
            return "L’arrêt peut être volontaire. Vérifiez que ce service doit rester actif avant de le démarrer."
    return None


def recommend(db: Session, incident: Incident, cause: Optional[str], gateway: DockerGateway) -> list[Recommendation]:
    """Actions adaptées à la cause : possibles d'abord, puis compatibilité, réussite passée, risque."""
    # La cible de l'alerte Docker prime sur une classe prédite pour l'application entière.
    exits = stops.observed(incident)
    if exits:
        targets = [
            (catalog.START, a.container, 1.0, stops.message(a), a.id)
            for a in exits if a.container.state == "exited"
        ]
    else:
        containers = db.scalars(select(Container).where(
            Container.application_id == incident.application_id, Container.state != "removed"
        )).all()
        targets = [
            (code, catalog.find_role(containers, role), compatibility, reason, None)
            for code, role, compatibility, reason in catalog.CAUSES.get(cause or "", ())
        ]
    items = []
    for code, container, compatibility, reason, alert_id in targets:
        if container is None:
            continue
        spec = catalog.ACTIONS_BY_CODE[code]
        risk = catalog.risk_for(spec, container)
        rate, past = _success_rate(db, code, container.id)
        items.append(
            Recommendation(
                spec=spec,
                container=container,
                compatibility=compatibility,
                reason=_approval_warning(incident, code, container) or reason,
                risk_level=risk,
                success_rate=rate,
                past_executions=past,
                blocked_by=check_preconditions(db, incident, spec, container, gateway, stop_alert_id=alert_id),
                requires_approval=alert_id is not None or requires_approval(incident, risk),
            )
        )
    # Une action jamais tentée compte comme neutre (0,5) : ni favorisée, ni écartée.
    return sorted(
        items,
        key=lambda r: (
            bool(r.blocked_by),
            -r.compatibility,
            -(r.success_rate if r.success_rate is not None else 0.5),
            RISK_ORDER[r.risk_level],
        ),
    )


# --- demande --------------------------------------------------------------------------


def back_to_investigation(db: Session, incident: Incident, comment: str, user: Optional[User] = None) -> None:
    if lifecycle.can_transition(incident.status, lifecycle.INVESTIGATING, manual=False):
        change_status(db, incident, lifecycle.INVESTIGATING, user, comment, manual=False)
    else:
        db.commit()


def cancel(db: Session, execution: RemediationExecution, reason: str, user: Optional[User] = None) -> None:
    """Rien n'a été exécuté : la demande est annulée et l'incident revient à un humain."""
    now = _now()
    execution.status = S.CANCELLED
    execution.error = reason[:500]
    execution.finished_at = now
    if execution.approval is not None and execution.approval.status == PENDING:
        execution.approval.status = CANCELLED
        execution.approval.decided_at = now
    audit.record(db, "remediation.cancelled", user, "remediation", execution.id, reason=reason)
    back_to_investigation(db, execution.incident, f"Remédiation annulée : {reason}", user)


def _dispatch(db: Session, execution: RemediationExecution, dispatch: Dispatcher) -> None:
    try:
        dispatch(execution.id)
    except Exception as exc:  # noqa: BLE001 - broker injoignable : ne pas laisser la demande en suspens
        logger.exception("Remédiation %s non transmise au worker.", execution.id)
        cancel(db, execution, "worker de remédiation injoignable")
        raise ConflictException("Le worker de remédiation est injoignable : remédiation annulée.") from exc


def request_remediation(
    db: Session,
    incident: Incident,
    action_code: str,
    container: Container,
    gateway: DockerGateway,
    dispatch: Dispatcher,
    user: Optional[User] = None,
    *,
    stop_alert: Optional[Alert] = None,
) -> RemediationExecution:
    """Crée la demande. Selon la politique, elle part au worker ou attend un Admin."""
    spec = catalog.ACTIONS_BY_CODE.get(action_code)
    action = db.execute(
        select(RemediationAction).where(RemediationAction.code == action_code)
    ).scalar_one_or_none()
    if spec is None or action is None:
        raise ResourceNotFoundException(f"Action inconnue : {action_code}. Seules les actions du catalogue existent.")

    # Verrou sur l'application : deux demandes simultanées ne passent pas toutes les deux.
    db.refresh(incident.application, with_for_update=True)
    db.refresh(incident)
    if incident.status not in (lifecycle.DETECTED, lifecycle.INVESTIGATING, lifecycle.REOPENED):
        db.rollback()
        raise ConflictException(f"L'incident est « {incident.status} » : aucune remédiation ne peut être demandée.")
    db.refresh(container)
    if stop_alert is not None:
        if stop_alert not in stops.pending(db, incident):
            db.rollback()
            raise ConflictException("Cet arrêt n’attend plus de demande.")
    problems = check_preconditions(db, incident, spec, container, gateway, automatic=user is None,
                                   stop_alert_id=stop_alert.id if stop_alert else None)
    if problems:
        db.rollback()
        raise PreconditionFailedException("Remédiation refusée : " + " ; ".join(problems) + ".")

    now = _now()
    risk = catalog.risk_for(spec, container)
    warning = _approval_warning(incident, action_code, container)
    needs_approval = stop_alert is not None or warning is not None or requires_approval(incident, risk)
    logs = []
    if stop_alert is not None:
        logs.append({"at": now.isoformat(), "kind": "docker_stop", "alert_id": stop_alert.id,
                     "message": stops.message(stop_alert)})
    if warning:
        logs.append({"at": now.isoformat(), "kind": "approval_warning", "message": warning})
    execution = RemediationExecution(
        incident=incident,
        action=action,
        container=container,
        status=S.ACTION_REQUESTED if needs_approval else S.ACTION_APPROVED,
        risk_level=risk,
        origin=S.ORIGIN_USER if user else S.ORIGIN_POLICY,
        requested_by_id=user.id if user else None,
        requested_at=now,
        approved_at=None if needs_approval else now,
        attempts=0,
        logs=logs,
    )
    db.add(execution)
    db.flush()
    audit.record(
        db, "remediation.requested", user, "remediation", execution.id,
        incident_id=incident.id, action=action_code, container=container.name, risk=risk,
        environment=incident.application.environment.name, needs_approval=needs_approval,
    )
    if needs_approval:
        execution.approval = Approval(status=PENDING, created_at=now)
        message = f"{spec.name} ({container.name}) : approbation d'un Admin demandée, risque {RISK_LABELS[risk]}."
        if warning:
            message += " " + warning
        change_status(
            db, incident, lifecycle.AWAITING_APPROVAL, user, message, manual=False,
        )
    else:
        incident.events.append(
            IncidentEvent(
                kind="remediation", created_at=now, user_id=user.id if user else None,
                comment=f"{spec.name} ({container.name}) : autorisée par la politique (risque {RISK_LABELS[risk]}).",
            )
        )
        audit.record(db, "remediation.approved_by_policy", None, "remediation", execution.id)
        db.commit()
        _dispatch(db, execution, dispatch)
    logger.info("Remédiation %s : %s sur %s (%s).", execution.id, action_code, container.name, execution.status)
    return execution


def _confirmed_api_exit(db: Session, incident: Incident, api: Container) -> bool:
    """Une API déduite du nom Compose ne suffit pas pour décider d'une relance."""
    alert = stops.latest_exit(incident, api)
    if not alert or alert.observed_value in (None, 0) or _utc(alert.detected_at) < _now() - timedelta(minutes=3):
        return False
    # Un SIGTERM ne déclenche qu'une demande soumise à l'Admin en production.
    if alert.observed_value == 143 and not incident.application.environment.is_production:
        return False
    return db.scalar(select(HealthCheckResult.id).where(
        HealthCheckResult.container_id == api.id,
        HealthCheckResult.success.is_(True),
        HealthCheckResult.checked_at >= alert.detected_at - timedelta(minutes=2),
        HealthCheckResult.checked_at < alert.detected_at,
    ).limit(1)) is not None


def propose_starts(
    db: Session, incident: Incident, gateway: DockerGateway, dispatch: Dispatcher
) -> Optional[RemediationExecution]:
    """Demande une décision pour la première cible encore arrêtée et autorisée."""
    for alert in stops.pending(db, incident):
        try:
            return request_remediation(db, incident, catalog.START, alert.container, gateway, dispatch,
                                       stop_alert=alert)
        except (ConflictException, PreconditionFailedException) as exc:
            logger.info("Arrêt Docker %s : demande différée (%s).", alert.id, exc.message)
    return None


def resume_starts(db: Session, gateway: DockerGateway, dispatch: Dispatcher) -> None:
    """Reprendre les arrêts groupés après la décision précédente ou un diagnostic déjà enregistré."""
    stmt = (select(Incident).join(Incident.alerts).join(Alert.container)
            .where(Incident.status == lifecycle.INVESTIGATING, Alert.code.in_(stops.EXIT_CODES),
                   Alert.evidence["stopped_docker_id"].as_string() == Container.docker_id,
                   Container.state == "exited", Container.is_monitored.is_(True),
                   Container.is_remediation_allowed.is_(True), Container.maintenance.is_(False))
            .order_by(Incident.id))
    for incident in db.scalars(stmt).unique().all():
        propose_starts(db, incident, gateway, dispatch)


def propose_from_diagnosis(
    db: Session, incident: Incident, diagnosis: Diagnosis, gateway: DockerGateway, dispatch: Dispatcher
) -> Optional[RemediationExecution]:
    """Propose la meilleure action réalisable pour une cause sûre. Une seule proposition par diagnostic."""
    if incident.application.environment.is_production and any(
        a.code in stops.EXIT_CODES and (a.evidence or {}).get("state") == "exited" for a in incident.alerts
    ):
        # Une première découverte ou une cible non autorisée ne justifie pas de démarrer un autre service.
        return propose_starts(db, incident, gateway, dispatch)
    if diagnosis.uncertain or any(a.code == REPEATED_FAILURE for a in incident.alerts):
        return None
    best = next((r for r in recommend(db, incident, diagnosis.cause, gateway) if not r.blocked_by), None)
    if best is None:
        logger.info("Incident %s : aucune action réalisable pour %s.", incident.id, diagnosis.cause)
        return None
    api = catalog.find_role(incident.application.containers, catalog.API)
    if api is None or not (api.labels or {}).get(HEALTHCHECK_URL_LABEL):
        if api is None or best.container.id != api.id or best.spec.code != catalog.START:
            return None
        if not _confirmed_api_exit(db, incident, api):
            return None
    try:
        return request_remediation(db, incident, best.spec.code, best.container, gateway, dispatch)
    except (ConflictException, PreconditionFailedException) as exc:
        logger.info("Incident %s : proposition abandonnée (%s).", incident.id, exc.message)
        return None


# --- approbation ----------------------------------------------------------------------


def _pending_approval(db: Session, approval_id: int) -> Approval:
    """Verrouille la demande : deux décisions simultanées ne passent pas toutes les deux."""
    approval = db.get(Approval, approval_id)
    if approval is None:
        raise ResourceNotFoundException("Demande d'approbation introuvable.")
    _lock(db, approval.execution_id)
    db.refresh(approval)
    if approval.status != PENDING:
        status = approval.status
        db.rollback()
        raise ConflictException(f"Cette demande est déjà traitée ({status}).")
    return approval


def approve(
    db: Session, approval_id: int, admin: User, comment: Optional[str], gateway: DockerGateway, dispatch: Dispatcher
) -> RemediationExecution:
    approval = _pending_approval(db, approval_id)
    execution = approval.execution
    spec = catalog.ACTIONS_BY_CODE[execution.action.code]
    problems = check_preconditions(db, execution.incident, spec, execution.container, gateway, execution.id)
    if execution.incident.status != lifecycle.AWAITING_APPROVAL:
        problems.append(f"l'incident n'attend plus d'approbation ({execution.incident.status})")
    if problems:
        reason = " ; ".join(problems)
        cancel(db, execution, reason, admin)
        raise PreconditionFailedException(f"Approbation impossible, la situation a changé : {reason}.")

    now = _now()
    approval.status = APPROVED
    approval.decided_at = now
    approval.decided_by_id = admin.id
    approval.comment = comment
    execution.status = S.ACTION_APPROVED
    execution.approved_at = now
    execution.incident.events.append(
        IncidentEvent(kind="remediation", created_at=now, user_id=admin.id, comment=comment or "Remédiation approuvée.")
    )
    audit.record(db, "remediation.approved", admin, "remediation", execution.id, comment=comment)
    db.commit()
    _dispatch(db, execution, dispatch)
    return execution


def reject(db: Session, approval_id: int, admin: User, comment: str) -> RemediationExecution:
    approval = _pending_approval(db, approval_id)
    execution = approval.execution
    now = _now()
    approval.status = REJECTED
    approval.decided_at = now
    approval.decided_by_id = admin.id
    approval.comment = comment
    execution.status = S.REJECTED
    execution.finished_at = now
    audit.record(db, "remediation.rejected", admin, "remediation", execution.id, comment=comment)
    back_to_investigation(db, execution.incident, f"Remédiation refusée : {comment}", admin)
    return execution


# --- entretien ------------------------------------------------------------------------


def _lock(db: Session, execution_id: int) -> RemediationExecution:
    """Relit et verrouille la demande : le worker ne peut pas la prendre en charge en même temps."""
    return db.execute(
        select(RemediationExecution)
        .where(RemediationExecution.id == execution_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()


def _active_ids(db: Session, *conditions) -> list[int]:
    return list(
        db.execute(
            select(RemediationExecution.id).where(
                RemediationExecution.status.in_(S.ACTIVE), RemediationExecution.finished_at.is_(None), *conditions
            )
        ).scalars()
    )


def cancel_waiting(db: Session, incident: Incident, reason: str, user: Optional[User] = None) -> bool:
    """Un humain reprend l'incident : la demande pas encore commencée est annulée (True s'il y en avait une)."""
    cancelled = False
    for execution_id in _active_ids(db, RemediationExecution.incident_id == incident.id):
        execution = _lock(db, execution_id)
        if execution.started_at is not None:
            db.rollback()
            raise ConflictException("La remédiation a déjà commencé : attendez la fin de la vérification.")
        cancel(db, execution, reason, user)
        cancelled = True
    return cancelled


def expire_stale(db: Session, now: Optional[datetime] = None) -> int:
    """Remédiations restées bloquées : worker arrêté avant ou pendant l'exécution."""
    now = now or _now()
    limit = timedelta(seconds=get_settings().remediation_stale_seconds)
    count = 0
    for execution_id in _active_ids(db, RemediationExecution.status != S.ACTION_REQUESTED):
        execution = _lock(db, execution_id)
        # Une vérification configurée à 600 s peut encore être en cours après 10 min.
        timeout = max(limit, timedelta(seconds=750)) if execution.executed_at else limit
        if execution.finished_at is not None or now - _utc(execution.started_at or execution.approved_at) <= timeout:
            db.rollback()
            continue
        count += 1
        if execution.started_at is None:
            cancel(db, execution, "jamais prise en charge par le worker de remédiation")
            continue
        execution.status = S.RECOVERY_FAILED if execution.executed_at else S.EXECUTION_FAILED
        execution.error = "worker interrompu : résultat inconnu"
        execution.finished_at = now
        audit.record(db, "remediation.failed", None, "remediation", execution.id, reason=execution.error)
        back_to_investigation(db, execution.incident, f"Remédiation interrompue : {execution.error}")
    return count
