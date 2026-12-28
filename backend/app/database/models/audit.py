"""Journal d'audit (cahier des charges §5.11) : ajout seul, jamais modifiable.

Deux protections : ce module refuse toute modification passant par l'ORM, et un
trigger PostgreSQL (migration a7b9d1e35f68) refuse UPDATE, DELETE et TRUNCATE.
Pas de clé étrangère vers users : la suppression d'un compte ne doit pas toucher
au journal, qui garde l'identifiant et l'email de l'auteur.
"""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, Integer, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.database.models.base import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    # NULL quand l'action vient du système (politique, worker).
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    user_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    target_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class AuditLogImmutableError(RuntimeError):
    """Le journal d'audit n'est jamais modifié ni supprimé."""


@event.listens_for(AuditLog, "before_update")
@event.listens_for(AuditLog, "before_delete")
def _refuse_change(mapper, connection, target) -> None:
    raise AuditLogImmutableError("Le journal d'audit est en ajout seul.")
