"""Chaos Lab (cahier des charges §5.12) : scénarios de panne et exécutions étiquetées.

Chaque exécution (ChaosRun) enregistre l'heure de début et de fin de la panne,
sa classe (l'étiquette) et ses paramètres : c'est la vérité terrain du jeu de
données d'apprentissage.
"""
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.models.base import Base

if TYPE_CHECKING:
    from app.database.models.container import Container


class ChaosScenario(Base):
    """Scénario du catalogue (seedé depuis app.modules.chaos.catalog, jamais saisi librement)."""

    __tablename__ = "chaos_scenarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    # Classe de cause produite par le scénario (étiquette du jeu de données).
    label: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    # Service Compose visé dans le projet de laboratoire (ex. lab-api, lab-db).
    target_service: Mapped[str] = mapped_column(String(100), nullable=False)
    method: Mapped[str] = mapped_column(String(32), nullable=False)
    min_duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    max_duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    # Bornes de l'intensité, ex. {"error_rate": [0.3, 0.9]}.
    parameter_bounds: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ChaosRun(Base):
    """Une injection de panne : paramètres tirés au hasard (graine enregistrée) et horodatage."""

    __tablename__ = "chaos_runs"
    __table_args__ = (Index("ix_chaos_runs_fault_started", "fault_started_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scenario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("chaos_scenarios.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    container_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("containers.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    requested_by_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Campagne automatique d'origine (NULL pour une exécution lancée à la main).
    campaign: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    label: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    # pending → running → completed | failed
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False, index=True)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    fault_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    fault_ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Service de nouveau sain (health check OK) après la procédure d'arrêt.
    recovered_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    scenario: Mapped[ChaosScenario] = relationship("ChaosScenario")
    container: Mapped["Container"] = relationship("Container")
