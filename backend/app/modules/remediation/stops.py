"""Arrêts Docker observés en production, indépendamment du diagnostic ML."""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Alert, Container, Incident, RemediationExecution
from app.modules.detection.rules import REPEATED_FAILURE
from app.modules.incidents import lifecycle
from app.modules.remediation import catalog

EXIT_CODES = ("CONTAINER_EXITED_NONZERO", "CONTAINER_STOPPED")


def repeated(incident: Incident, container: Container) -> bool:
    return any(a.code == REPEATED_FAILURE and a.container_id == container.id
               and (a.evidence or {}).get("docker_id") == container.docker_id for a in incident.alerts)


def _utc(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def latest_exit(incident: Incident, container: Container) -> Alert | None:
    return next((
        alert for alert in reversed(incident.alerts)
        if alert.container_id == container.id and alert.code in EXIT_CODES
    ), None)


def observed(incident: Incident) -> list[Alert]:
    """Le dernier arrêt de chaque cible. Une ancienne réplique ne doit jamais être relancée."""
    if not incident.application.environment.is_production:
        return []
    latest = {a.container_id: a for a in incident.alerts if a.detector == "rule" and a.code in EXIT_CODES}
    return [
        a for a in latest.values()
        if (a.evidence or {}).get("stopped_docker_id") == a.container.docker_id
        and a.container.application_id == incident.application_id
    ]


def pending(db: Session, incident: Incident) -> list[Alert]:
    """Une seule décision par arrêt, même après un refus ou une annulation."""
    exits = observed(incident)
    if not exits:
        return []
    # Une reprise manuelle ou une réouverture ne doit pas rejouer les anciennes alertes.
    if any(e.to_status == lifecycle.INVESTIGATING and e.user_id is not None
           and e.from_status not in (lifecycle.AWAITING_APPROVAL, lifecycle.MAINTENANCE) for e in incident.events):
        return []
    previous = db.execute(select(RemediationExecution.container_id, RemediationExecution.requested_at)
                          .where(RemediationExecution.incident_id == incident.id)).all()
    candidates = []
    for alert in exits:
        c = alert.container
        if c.maintenance or c.state != "exited" or not c.is_monitored or not c.is_remediation_allowed or repeated(incident, c):
            continue
        if any(cid == c.id and _utc(at) >= _utc(alert.detected_at) for cid, at in previous):
            continue
        if any(e.to_status == lifecycle.REOPENED and _utc(e.created_at) > _utc(alert.detected_at) for e in incident.events):
            continue
        candidates.append(alert)
    # Restaurer les dépendances avant les services qui les utilisent.
    api = catalog.find_role(incident.application.containers, catalog.API)
    return sorted(candidates, key=lambda a: (not catalog.is_database(a.container), a.container != api, a.id))


def message(alert: Alert) -> str:
    code = f" (code de sortie {int(alert.observed_value)})" if alert.observed_value is not None else ""
    return f"Docker a détecté l’arrêt de {alert.container.name}{code}."


def source_id(execution: RemediationExecution) -> int | None:
    return next((log["alert_id"] for log in execution.logs or [] if log.get("kind") == "docker_stop"), None)
