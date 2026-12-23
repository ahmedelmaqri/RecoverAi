"""Diagnostic et remédiation contrôlée (cahier des charges §5.7 à §5.10, §6.1)."""
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.models.base import Base

if TYPE_CHECKING:
    from app.database.models.container import Container
    from app.database.models.incident import Incident
    from app.database.models.user import User


class Diagnosis(Base):
    """Cause probable d'un incident, avec ses preuves. Le score est indicatif (non calibré)."""

    __tablename__ = "diagnoses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Classe de cause, ou NULL si aucun diagnostic n'est possible (pas de modèle, pas assez de mesures).
    cause: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    uncertain: Mapped[bool] = mapped_column(Boolean, nullable=False)
    message: Mapped[str] = mapped_column(String(300), nullable=False)
    alternatives: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    top_features: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    model_version: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    incident: Mapped["Incident"] = relationship()


class RemediationAction(Base):
    """Action du catalogue fermé (seedée depuis app.modules.remediation.catalog)."""

    __tablename__ = "remediation_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)
    preconditions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False)


class RemediationExecution(Base):
    """Une demande de remédiation, de la proposition au résultat vérifié."""

    __tablename__ = "remediation_executions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("remediation_actions.id", ondelete="RESTRICT"), nullable=False
    )
    container_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("containers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Statuts : app.modules.remediation.statuses
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # Risque retenu pour cette cible (redémarrer une base est plus risqué que redémarrer une API).
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)
    # "user" (demandée par un utilisateur) ou "policy" (proposée automatiquement)
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    requested_by_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    recovered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    logs: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    incident: Mapped["Incident"] = relationship()
    action: Mapped[RemediationAction] = relationship()
    container: Mapped["Container"] = relationship()
    requested_by: Mapped[Optional["User"]] = relationship()
    approval: Mapped[Optional["Approval"]] = relationship(back_populates="execution", uselist=False)
    verification: Mapped[Optional["RecoveryVerification"]] = relationship(uselist=False)


class Approval(Base):
    """Décision d'un Admin sur une remédiation que la politique n'autorise pas automatiquement."""

    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    execution_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("remediation_executions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    # PENDING → APPROVED | REJECTED | CANCELLED
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    execution: Mapped[RemediationExecution] = relationship(back_populates="approval")
    decided_by: Mapped[Optional["User"]] = relationship()


class RecoveryVerification(Base):
    """Contrôle du rétablissement, indépendant de l'exécution (cahier §5.10)."""

    __tablename__ = "recovery_verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    execution_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("remediation_executions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recovered: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Un relevé par passage : état, santé, HTTP, dépendances, métriques, nouvelles erreurs.
    checks: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
