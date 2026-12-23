"""Consultation du journal d'audit : Admin seulement, aucune route de modification (cahier §5.11)."""
from datetime import datetime
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.pagination import Page, PaginationParams
from app.core.permissions import require_admin
from app.database import get_db
from app.database.models import AuditLog, User

router = APIRouter(tags=["Audit"])


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    user_id: Optional[int] = None
    user_email: Optional[str] = None
    action: str
    target_type: Optional[str] = None
    target_id: Optional[int] = None
    details: dict[str, Any]


@router.get("/audit-logs", response_model=Page[AuditLogResponse], summary="Journal d'audit")
def list_audit_logs(
    _: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    pagination: Annotated[PaginationParams, Depends()],
    action: Optional[str] = Query(None, description="Filtrer par action, ex. remediation.approved"),
    user_id: Optional[int] = Query(None),
) -> Page[AuditLogResponse]:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if user_id is not None:
        stmt = stmt.where(AuditLog.user_id == user_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    logs = db.execute(
        stmt.order_by(AuditLog.id.desc()).limit(pagination.limit).offset(pagination.offset)
    ).scalars()
    return Page(
        items=[AuditLogResponse.model_validate(entry) for entry in logs],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )
