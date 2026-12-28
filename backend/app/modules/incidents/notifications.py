"""Notifications internes construites à partir du journal des incidents."""
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.pagination import Page, PaginationParams
from app.core.permissions import require_operator_or_admin
from app.database import get_db
from app.database.models import Application, Incident, IncidentEvent, NotificationRead, User
from app.modules.incidents import lifecycle as states

router = APIRouter(prefix="/notifications", tags=["Notifications"])
DbSession = Annotated[Session, Depends(get_db)]
MemberUser = Annotated[User, Depends(require_operator_or_admin)]


class Notification(BaseModel):
    id: int
    created_at: datetime
    incident_id: int
    title: str
    application: str
    to_status: str
    read: bool


class NotificationPage(Page[Notification]):
    unread: int


class ReadRequest(BaseModel):
    event_id: int = Field(gt=0)
    # La borne évite de lire une nouvelle notification reçue pendant le clic.
    through: bool = False


def _notifiable():
    return or_(
        IncidentEvent.kind == "created",
        and_(
            IncidentEvent.kind == "status_changed",
            or_(
                IncidentEvent.to_status.in_([states.AWAITING_APPROVAL, states.REOPENED, states.RESOLVED]),
                and_(
                    IncidentEvent.from_status.in_([states.REMEDIATING, states.VERIFYING_RECOVERY]),
                    IncidentEvent.to_status == states.INVESTIGATING,
                ),
            ),
        ),
    )


@router.get("")
def notifications(
    db: DbSession, user: MemberUser, pagination: Annotated[PaginationParams, Depends()], unread_only: bool = False
) -> NotificationPage:
    read = NotificationRead.event_id.is_not(None)
    base = (
        select(IncidentEvent)
        .outerjoin(NotificationRead, and_(NotificationRead.event_id == IncidentEvent.id, NotificationRead.user_id == user.id))
        .where(_notifiable())
    )
    total, marked = db.execute(base.with_only_columns(func.count(IncidentEvent.id), func.count(NotificationRead.event_id))).one()
    unread = total - marked
    if unread_only:
        base = base.where(~read)
    query = (
        base.join(Incident, Incident.id == IncidentEvent.incident_id)
        .join(Application, Application.id == Incident.application_id)
        .with_only_columns(
            IncidentEvent.id, IncidentEvent.created_at, IncidentEvent.incident_id, Incident.title,
            Application.name.label("application"), IncidentEvent.to_status, read.label("read"),
        )
        .order_by(IncidentEvent.id.desc()).limit(pagination.limit).offset(pagination.offset)
    )
    return NotificationPage(
        items=[Notification.model_validate(row) for row in db.execute(query).mappings()],
        total=unread if unread_only else total, unread=unread, limit=pagination.limit, offset=pagination.offset,
    )


@router.post("/read", status_code=204)
def mark_read(payload: ReadRequest, db: DbSession, user: MemberUser) -> None:
    bound = IncidentEvent.id <= payload.event_id if payload.through else IncidentEvent.id == payload.event_id
    events = select(literal(user.id), IncidentEvent.id).where(_notifiable(), bound)
    # Les clics simultanés depuis deux onglets doivent rester idempotents.
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    stmt = insert(NotificationRead).from_select(["user_id", "event_id"], events)
    db.execute(stmt.on_conflict_do_nothing())
    db.commit()
