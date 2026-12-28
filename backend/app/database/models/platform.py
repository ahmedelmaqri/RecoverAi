from sqlalchemy import JSON, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.models.base import Base


class PlatformSettings(Base):
    """Seules les préférences explicitement modifiées sont persistées."""
    __tablename__ = "platform_settings"
    __table_args__ = (CheckConstraint("id = 1", name="chk_platform_settings_singleton"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    overrides: Mapped[dict] = mapped_column(JSON, nullable=False)
