"""Écriture du journal d'audit (cahier §5.11)."""
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.database.models import AuditLog, User


def record(
    db: Session,
    action: str,
    user: Optional[User] = None,
    target_type: Optional[str] = None,
    target_id: Optional[int] = None,
    /,  # « action » ou « user » peuvent aussi être des clés de `details`
    **details: Any,
) -> AuditLog:
    """Ajoute une ligne au journal, dans la transaction en cours : l'appelant fait le commit."""
    entry = AuditLog(
        created_at=datetime.now(timezone.utc),
        user_id=user.id if user else None,
        user_email=user.email if user else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )
    db.add(entry)
    return entry
