from typing import TYPE_CHECKING
from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.database.models.application import Application


class Container(Base, TimestampMixin):
    """Conteneur Docker cible rattaché à une application."""

    __tablename__ = "containers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    docker_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    application_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("applications.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    image: Mapped[str] = mapped_column(String(255), nullable=False)
    service_name: Mapped[str] = mapped_column(String(100), nullable=True)

    # Drapeaux de sécurité stricts (Section 4.3 & 5.3) : False par défaut
    is_monitored: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_remediation_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relation vers l'application
    application: Mapped["Application"] = relationship("Application", back_populates="containers")

    def __repr__(self) -> str:
        return (
            f"<Container(id={self.id}, name='{self.name}', docker_id='{self.docker_id[:12]}', "
            f"monitored={self.is_monitored}, remediation={self.is_remediation_allowed})>"
        )
