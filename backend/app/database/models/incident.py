"""Détection et incidents (cahier des charges §5.5, §5.6).

Une alerte est un fait daté produit par un détecteur (règle ou z-score robuste),
avec ses preuves. Les alertes d'une même application à moins de 2 minutes
d'intervalle sont rattachées au même incident. Chaque changement d'un incident
(statut, commentaire, alerte rattachée) est un IncidentEvent horodaté et attribuable.
"""
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.database.models.application import Application
    from app.database.models.container import Container
    from app.database.models.user import User


class Incident(TimestampMixin, Base):
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # Cycle de vie : app.modules.incidents.lifecycle
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_alert_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    application: Mapped["Application"] = relationship()
    alerts: Mapped[list["Alert"]] = relationship(back_populates="incident", order_by="Alert.detected_at")
    events: Mapped[list["IncidentEvent"]] = relationship(
        back_populates="incident", order_by="IncidentEvent.id", cascade="all, delete-orphan"
    )


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_container_detected", "container_id", "detected_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    container_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("containers.id", ondelete="CASCADE"), nullable=False
    )
    incident_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    # "rule" (fait observé) ou "zscore" (écart statistique)
    detector: Mapped[str] = mapped_column(String(16), nullable=False)
    # Code de la règle (ex. CONTAINER_STOPPED) ou métrique du z-score (ex. cpu_percent)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(String(300), nullable=False)
    observed_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    zscore: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # État de la baseline au moment de l'alerte : collecting / learning / ready
    baseline_state: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    low_confidence: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evidence: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    container: Mapped["Container"] = relationship()
    incident: Mapped[Optional[Incident]] = relationship(back_populates="alerts")


class IncidentEvent(Base):
    __tablename__ = "incident_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # "created", "status_changed", "comment", "alert_attached"
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    to_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # NULL quand l'événement vient du système (détection automatique)
    user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    alert_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("alerts.id", ondelete="SET NULL"), nullable=True
    )

    incident: Mapped[Incident] = relationship(back_populates="events")
    user: Mapped[Optional["User"]] = relationship()

    @property
    def user_name(self) -> Optional[str]:
        return (self.user.full_name or self.user.email) if self.user else None


class NotificationRead(Base):
    """Une lecture par compte et par événement, partagée entre les sessions."""

    __tablename__ = "notification_reads"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("incident_events.id", ondelete="CASCADE"), primary_key=True)
