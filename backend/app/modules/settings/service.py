from math import ceil

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictException
from app.database.models import PlatformSettings, User
from app.modules.audit import service as audit


class Preferences(BaseModel):
    """Liste fermée des champs publics. Les valeurs absentes héritent de la configuration."""
    model_config = ConfigDict(extra="forbid", strict=True)

    collection_interval_seconds: int = Field(default_factory=lambda: get_settings().collection_interval_seconds, ge=5, le=60)
    cpu_threshold: int = Field(default=90, ge=1, le=100)
    memory_threshold: int = Field(default=90, ge=1, le=100)
    remediation_verify_seconds: int = Field(default_factory=lambda: get_settings().remediation_verify_seconds, ge=10, le=600)
    notifications_enabled: bool = True


def read_preferences(db: Session) -> Preferences:
    values = db.scalar(select(PlatformSettings.overrides).where(PlatformSettings.id == 1))
    return Preferences.model_validate(values or {})


def update_preferences(db: Session, user: User, patch: Preferences) -> Preferences:
    # Sérialiser les modifications partielles de deux administrateurs.
    row = db.get(PlatformSettings, 1, with_for_update=True)
    if row is None:
        row = PlatformSettings(id=1, overrides={})
        db.add(row)
    current = Preferences.model_validate(row.overrides)
    changes = {key: value for key, value in patch.model_dump(exclude_unset=True).items() if value != getattr(current, key)}
    if "remediation_verify_seconds" in changes:
        config = get_settings()
        minimum = ceil((config.remediation_verify_successes - 1) * config.remediation_verify_poll_seconds)
        if changes["remediation_verify_seconds"] < minimum:
            raise ConflictException(f"Les contrôles successifs nécessitent au moins {minimum} secondes.")
    if changes:
        row.overrides = {**row.overrides, **changes}
        if "collection_interval_seconds" in changes:
            changes["previous_interval_seconds"] = current.collection_interval_seconds
        audit.record(db, "settings.updated", user, "platform_settings", 1, **changes)
        db.commit()
    return Preferences.model_validate(row.overrides)
