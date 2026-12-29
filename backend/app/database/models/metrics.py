"""Mesures collectées sur les conteneurs surveillés (cahier des charges §5.4 et §6.2).

Règle : une collecte en échec est enregistrée avec status="error" et son message ;
les valeurs manquantes restent NULL et ne sont jamais remplacées par zéro.
Rétention : 7 jours (purge quotidienne), index sur (container_id, instant).
"""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.models.base import Base
from app.database.models.container import Container

# BIGINT sous PostgreSQL ; INTEGER sous SQLite (seul type auto-incrémenté).
BigId = BigInteger().with_variant(Integer, "sqlite")


class MetricSample(Base):
    @classmethod
    def current_for(cls, container: Container):
        scope = cls.container_id == container.id
        if container.instance_since is not None:
            scope &= cls.collected_at >= container.instance_since
        if container.monitoring_resumed_at is not None:
            scope &= cls.collected_at >= container.monitoring_resumed_at
        return scope

    __tablename__ = "metric_samples"
    __table_args__ = (Index("ix_metric_samples_container_collected", "container_id", "collected_at"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    container_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("containers.id", ondelete="CASCADE"), nullable=False
    )
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # "ok" : toutes les sources ont répondu ; "partial" : certaines ont échoué ; "error" : aucune donnée.
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # API Docker (état)
    state: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    health: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    restart_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    exit_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    oom_killed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)

    # API Docker (stats) — NULL si le conteneur ne tourne pas ou si la lecture échoue
    cpu_percent: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    memory_usage_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    memory_limit_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    memory_percent: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Logs Docker depuis la collecte précédente
    log_error_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    log_exception_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    log_connection_refused_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    log_timeout_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class HealthCheckResult(Base):
    @classmethod
    def current_for(cls, container: Container):
        scope = cls.container_id == container.id
        if container.instance_since is not None:
            scope &= cls.checked_at >= container.instance_since
        if container.monitoring_resumed_at is not None:
            scope &= cls.checked_at >= container.monitoring_resumed_at
        return scope

    __tablename__ = "health_check_results"
    __table_args__ = (Index("ix_health_check_results_container_checked", "container_id", "checked_at"),)

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    container_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("containers.id", ondelete="CASCADE"), nullable=False
    )
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    url: Mapped[str] = mapped_column(String(255), nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # Dépendances déclarées par l'application, ex. {"lab-db": "down"}
    dependencies: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
