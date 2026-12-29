"""Regroupement des alertes en incidents et transitions (cahier §5.6)."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictException
from app.database.models import Alert, Incident, IncidentEvent, User
from app.modules.detection.rules import CRITICAL
from app.modules.incidents import lifecycle


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _event(incident: Incident, kind: str, at: datetime, **fields) -> IncidentEvent:
    event = IncidentEvent(kind=kind, created_at=at, **fields)
    incident.events.append(event)
    return event


def attach_alert(db: Session, alert: Alert, application_id: int) -> Incident:
    """Rattache l'alerte à l'incident ouvert de l'application si sa dernière alerte date de moins de 2 min."""
    window = timedelta(seconds=get_settings().incident_grouping_seconds)
    candidates = db.execute(
        select(Incident)
        .where(Incident.application_id == application_id, Incident.status.in_(lifecycle.OPEN_STATUSES))
        .order_by(Incident.last_alert_at.desc())
    ).scalars()
    detected = _utc(alert.detected_at)
    incident = next((i for i in candidates if detected - _utc(i.last_alert_at) <= window), None)

    if incident is None:
        incident = Incident(
            application_id=application_id,
            title=alert.message[:200],
            status=lifecycle.DETECTED,
            severity=alert.severity,
            detected_at=detected,
            last_alert_at=detected,
        )
        db.add(incident)
        _event(incident, "created", detected, to_status=lifecycle.DETECTED)
    else:
        incident.last_alert_at = max(_utc(incident.last_alert_at), detected)
        if alert.severity == CRITICAL:
            incident.severity = CRITICAL
    alert.incident = incident
    db.flush()
    _event(incident, "alert_attached", detected, alert_id=alert.id, comment=alert.message)
    return incident


def change_status(
    db: Session, incident: Incident, target: str, user: Optional[User], comment: Optional[str] = None, manual: bool = True,
    *, commit: bool = True,
) -> Incident:
    if target not in lifecycle.ALL_STATUSES:
        raise ConflictException(f"Statut inconnu : {target}.")
    if not lifecycle.can_transition(incident.status, target, manual):
        raise ConflictException(f"Transition interdite : {incident.status} → {target}.")
    now = _now()
    previous = incident.status
    incident.status = target
    if target == lifecycle.RESOLVED:
        incident.resolved_at = now
    elif target in (lifecycle.CLOSED, lifecycle.OBSOLETE):
        incident.closed_at = now
    elif target == lifecycle.REOPENED:
        incident.resolved_at = None
        incident.closed_at = None
    _event(
        incident,
        "status_changed",
        now,
        from_status=previous,
        to_status=target,
        comment=comment,
        user_id=user.id if user else None,
    )
    if commit:
        db.commit()
        db.refresh(incident)
    return incident


def add_comment(db: Session, incident: Incident, user: User, comment: str) -> IncidentEvent:
    event = _event(incident, "comment", _now(), comment=comment, user_id=user.id)
    db.commit()
    db.refresh(event)
    return event
