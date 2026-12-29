from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.database.models.application import Application


class Container(Base, TimestampMixin):
    """Conteneur Docker cible rattaché à une application.

    Niveaux d'autorisation (cahier §4.3) : découvert → surveillé (is_monitored)
    → remédiation autorisée (is_remediation_allowed), plus cible de laboratoire
    (is_chaos_target). Tous False par défaut.
    """

    __tablename__ = "containers"

    __table_args__ = (
        CheckConstraint(
            "is_remediation_allowed = false OR is_monitored = true",
            name="chk_container_remediation_requires_monitoring",
        ),
    )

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

    # État observé lors de la dernière découverte (« removed » si absent du dernier scan)
    state: Mapped[str] = mapped_column(String(32), default="unknown", server_default="unknown", nullable=False)
    health: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    restart_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    ports: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    labels: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    # Borne des mesures en ligne. Un redémarrage conserve le même identifiant Docker.
    instance_since: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Drapeaux de sécurité stricts (Section 4.3 & 5.3) : False par défaut
    maintenance: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    monitoring_resumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_monitored: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_remediation_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_chaos_target: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    # Relation vers l'application
    application: Mapped["Application"] = relationship("Application", back_populates="containers")

    def __repr__(self) -> str:
        return (
            f"<Container(id={self.id}, name='{self.name}', docker_id='{self.docker_id[:12]}', "
            f"monitored={self.is_monitored}, remediation={self.is_remediation_allowed})>"
        )
