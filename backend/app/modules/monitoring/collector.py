"""Collecte périodique (cahier des charges §5.4).

Seuls les conteneurs surveillés (is_monitored) d'applications validées sont
collectés. Pour chacun : état Docker, stats CPU / mémoire, compteurs de motifs
dans les logs et, si disponible, un contrôle HTTP déclaré ou découvert dans Docker.

Une source en échec est enregistrée explicitement (status partial / error et
message) ; la valeur manquante reste NULL, jamais 0.
"""
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.settings.service import read_preferences
from app.database.models import (
    Application,
    ApplicationStatus,
    Container,
    HealthCheckResult,
    MetricSample,
)
from app.integrations.docker import ContainerNotFoundError, DockerGateway, DockerUnavailableError
from app.modules.monitoring.endpoints import health_url

logger = logging.getLogger("recoverai.monitoring")

REMOVED_STATE = "removed"

LOG_PATTERNS: dict[str, re.Pattern[str]] = {
    "log_error_count": re.compile(r"\bERROR\b"),
    "log_exception_count": re.compile(r"Exception"),
    "log_connection_refused_count": re.compile(r"connection refused", re.IGNORECASE),
    "log_timeout_count": re.compile(r"time(d)?[ _-]?out", re.IGNORECASE),
}


@dataclass
class CollectionSummary:
    containers: int = 0
    ok: int = 0
    partial: int = 0
    error: int = 0
    health_checks: int = 0


def count_log_patterns(logs: str) -> dict[str, int]:
    """Nombre de lignes contenant chaque motif."""
    counts = dict.fromkeys(LOG_PATTERNS, 0)
    for line in logs.splitlines():
        for key, pattern in LOG_PATTERNS.items():
            if pattern.search(line):
                counts[key] += 1
    return counts


def _extract_dependencies(response: httpx.Response) -> Optional[dict[str, Any]]:
    try:
        body = response.json()
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    for candidate in (body, body.get("detail")):
        if isinstance(candidate, dict) and isinstance(candidate.get("dependencies"), dict):
            return candidate["dependencies"]
    return None


def run_health_check(container: Container, url: str, http: httpx.Client, now: datetime) -> HealthCheckResult:
    result = HealthCheckResult(container_id=container.id, checked_at=now, url=url[:255], success=False)
    started = time.perf_counter()
    try:
        response = http.get(url)
    except httpx.HTTPError as exc:
        result.error = f"{type(exc).__name__}: {exc}"[:500]
        return result
    result.latency_ms = round((time.perf_counter() - started) * 1000, 2)
    result.status_code = response.status_code
    result.success = response.is_success
    result.dependencies = _extract_dependencies(response)
    return result


def monitored_containers(db: Session, container_id: Optional[int] = None) -> list[Container]:
    stmt = (
        select(Container)
        .join(Container.application)
        .where(
            Container.is_monitored.is_(True),
            Container.state != REMOVED_STATE,
            Application.status == ApplicationStatus.VALIDATED,
        )
        .order_by(Container.id)
    )
    if container_id is not None:
        stmt = stmt.where(Container.id == container_id)
    return list(db.execute(stmt).scalars())


def _last_collection(db: Session, container_id: int) -> Optional[datetime]:
    return db.execute(
        select(MetricSample.collected_at)
        .where(MetricSample.container_id == container_id)
        .order_by(MetricSample.collected_at.desc())
        .limit(1)
    ).scalar_one_or_none()


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def collect_container(
    db: Session, container: Container, gateway: DockerGateway, http: httpx.Client, now: datetime
) -> tuple[MetricSample, Optional[HealthCheckResult]]:
    sample = MetricSample(container_id=container.id, collected_at=now)
    errors: list[str] = []

    # 1. État (inspect) — sans lui, aucune autre source Docker n'est fiable.
    info = None
    try:
        info = gateway.inspect_container(container.docker_id)
    except (ContainerNotFoundError, DockerUnavailableError) as exc:
        errors.append(f"inspect: {exc}")

    if info is not None:
        sample.state = info.state
        sample.health = info.health
        sample.restart_count = info.restart_count
        sample.exit_code = info.exit_code
        sample.oom_killed = info.oom_killed
        container.state = info.state
        container.health = info.health
        container.restart_count = info.restart_count

        # 2. Stats : uniquement si le conteneur tourne (sinon NULL, pas 0).
        if info.state == "running":
            try:
                usage = gateway.container_stats(container.docker_id)
                sample.cpu_percent = usage.cpu_percent
                sample.memory_usage_bytes = usage.memory_usage_bytes
                sample.memory_limit_bytes = usage.memory_limit_bytes
                sample.memory_percent = usage.memory_percent
            except (ContainerNotFoundError, DockerUnavailableError) as exc:
                errors.append(f"stats: {exc}")

        # 3. Logs depuis la collecte précédente.
        last = _last_collection(db, container.id)
        since = _as_utc(last) if last else now - timedelta(seconds=read_preferences(db).collection_interval_seconds)
        try:
            counts = count_log_patterns(gateway.container_logs(container.docker_id, since, until=now))
            for key, value in counts.items():
                setattr(sample, key, value)
        except (ContainerNotFoundError, DockerUnavailableError) as exc:
            errors.append(f"logs: {exc}")

    # 4. Health check HTTP (indépendant de Docker).
    health_result = None
    try:
        url = health_url(container, gateway, inspected=info)
    except (ContainerNotFoundError, DockerUnavailableError) as exc:
        errors.append(f"health check: {exc}")
        url = None
    if url:
        health_result = run_health_check(container, url, http, now)

    if info is None:
        sample.status = "error"
    elif errors:
        sample.status = "partial"
    else:
        sample.status = "ok"
    sample.error = "; ".join(errors)[:500] or None
    return sample, health_result


def collect_once(
    db: Session,
    gateway: DockerGateway,
    http: Optional[httpx.Client] = None,
    now: Optional[datetime] = None,
) -> CollectionSummary:
    settings = get_settings()
    now = now or datetime.now(timezone.utc)
    summary = CollectionSummary()
    owns_http = http is None
    http = http or httpx.Client(timeout=settings.health_check_timeout_seconds)
    try:
        for container in monitored_containers(db):
            sample, health_result = collect_container(db, container, gateway, http, now)
            db.add(sample)
            summary.containers += 1
            setattr(summary, sample.status, getattr(summary, sample.status) + 1)
            if health_result is not None:
                db.add(health_result)
                summary.health_checks += 1
        db.commit()
    finally:
        if owns_http:
            http.close()
    logger.info("Collecte : %s", summary)
    return summary


def purge_old_metrics(db: Session, now: Optional[datetime] = None) -> int:
    """Supprime les mesures plus anciennes que la rétention (7 jours par défaut)."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=get_settings().metrics_retention_days)
    samples = db.execute(delete(MetricSample).where(MetricSample.collected_at < cutoff)).rowcount
    checks = db.execute(delete(HealthCheckResult).where(HealthCheckResult.checked_at < cutoff)).rowcount
    db.commit()
    logger.info("Purge : %s mesures et %s health checks supprimés (avant %s).", samples, checks, cutoff)
    return samples + checks
