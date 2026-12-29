"""Maintenance explicite et archivage des incidents d'instances remplacées."""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import ConflictException
from app.database.models import Alert, ChaosRun, Container, Incident, RemediationExecution, User
from app.integrations.docker import DiscoveredContainer
from app.modules.audit import service as audit
from app.modules.incidents import lifecycle as L
from app.modules.incidents.service import change_status
from app.modules.remediation import statuses as S


def _active(db: Session, condition) -> bool:
    return db.scalar(select(RemediationExecution.id).where(
        condition, RemediationExecution.status.in_(S.ACTIVE), RemediationExecution.finished_at.is_(None)
    ).limit(1)) is not None


def set_maintenance(db: Session, container: Container, enabled: bool, user: User) -> None:
    """Le routeur valide ensemble les droits, les transitions et leur audit."""
    affected = select(Alert.incident_id).where(Alert.container_id == container.id)
    if enabled and (_active(db, (RemediationExecution.container_id == container.id)
                           | RemediationExecution.incident_id.in_(affected)) or db.scalar(
        select(ChaosRun.id).where(ChaosRun.container_id == container.id,
                                  ChaosRun.status.in_(("running", "pending"))).limit(1)
    )):
        raise ConflictException("Terminez ou annulez la demande, la réparation ou le test en cours.")
    container.maintenance = enabled
    if not enabled:
        container.monitoring_resumed_at = datetime.now(timezone.utc)
    audit.record(db, "container.maintenance", user, "container", container.id,
                 name=container.name, maintenance=enabled)
    candidates = select(Incident).where(
        Incident.alerts.any(Alert.container_id == container.id),
        Incident.status.in_((L.DETECTED, L.INVESTIGATING, L.REOPENED) if enabled else (L.MAINTENANCE,)),
    ).with_for_update()
    for incident in db.scalars(candidates):
        if enabled:
            if not all(a.container.maintenance for a in incident.alerts):
                continue
            target = L.MAINTENANCE
            reason = "Maintenance déclarée sur toutes les cibles de l’incident."
        else:
            target = next((e.from_status for e in reversed(incident.events) if e.to_status == L.MAINTENANCE),
                          L.INVESTIGATING)
            reason = "Fin de maintenance. Reprise du suivi sans présumer du rétablissement."
        change_status(db, incident, target, user, reason, manual=False, commit=False)
        audit.record(db, "incident.maintenance", user, "incident", incident.id,
                     incident_id=incident.id, maintenance=enabled, reason=reason)


def _replaced(alert: Alert, live: dict[str, DiscoveredContainer]) -> bool:
    current = live.get(alert.container.docker_id)
    if not current or current.compose_project != alert.container.application.compose_project:
        return False
    recorded = (alert.evidence or {}).get("docker_id")
    if recorded:
        return recorded != current.docker_id and recorded not in live
    # Pour les anciennes alertes, seule la date Created de Docker fait foi.
    # Ni la date du scan, ni un simple restart ne prouvent le remplacement.
    detected = alert.detected_at
    if detected.tzinfo is None:
        detected = detected.replace(tzinfo=timezone.utc)
    return current.created_at is not None and detected < current.created_at


def archive_replaced(db: Session, discovered: list[DiscoveredContainer]) -> None:
    live = {item.docker_id: item for item in discovered}
    candidates = select(Incident).where(
        Incident.status.in_((L.DETECTED, L.INVESTIGATING, L.MAINTENANCE))
    ).options(selectinload(Incident.alerts).selectinload(Alert.container)).with_for_update()
    for incident in db.scalars(candidates):
        if not incident.alerts or not all(_replaced(a, live) for a in incident.alerts):
            continue
        if _active(db, RemediationExecution.incident_id == incident.id):
            continue
        reason = "Toutes les alertes concernent des instances Docker remplacées. Rétablissement non confirmé."
        change_status(db, incident, L.OBSOLETE, None, reason, manual=False, commit=False)
        audit.record(db, "incident.obsolete", None, "incident", incident.id, incident_id=incident.id,
                     reason=reason, alerts=[a.id for a in incident.alerts])
