from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.permissions import require_admin, require_operator_or_admin
from app.database import get_db
from app.database.models import User
from app.modules.settings.service import Preferences, read_preferences, update_preferences

router = APIRouter(prefix="/settings", tags=["Paramètres"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("", summary="Réglages appliqués à la supervision")
def get_preferences(db: DbSession, _: Annotated[User, Depends(require_operator_or_admin)]) -> Preferences:
    return read_preferences(db)


@router.patch("", summary="Modifier les paramètres globaux")
def save_preferences(
    payload: Preferences, db: DbSession, admin: Annotated[User, Depends(require_admin)]
) -> Preferences:
    return update_preferences(db, admin, payload)
