"""Détection après chaque collecte : règles + z-score robuste → alertes → incidents (cahier §5.5, §5.6).

Pour chaque conteneur surveillé, on examine sa dernière mesure. Une mesure
n'est examinée qu'une fois : si une alerte porte déjà son horodatage, on passe.
"""
import logging
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Alert, Container, HealthCheckResult, MetricSample
from app.modules.detection import rules, zscore
from app.modules.settings.service import read_preferences
from app.modules.detection.rules import REPEATED_FAILURE, WARNING, evaluate_rules, repeated_failure
from app.modules.incidents.service import attach_alert
from app.modules.monitoring.collector import monitored_containers

logger = logging.getLogger("recoverai.detection")


@dataclass
class DetectionSummary:
    containers: int = 0
    alerts: int = 0
    incidents: int = 0


def _latest_samples(db: Session, container: Container, limit: int) -> list[MetricSample]:
    rows = db.execute(
        select(MetricSample)
        .where(MetricSample.current_for(container))
        .order_by(MetricSample.collected_at.desc())
        .limit(limit)
    ).scalars()
    return list(reversed(list(rows)))


def _latest_checks(db: Session, container: Container, limit: int) -> list[HealthCheckResult]:
    rows = db.execute(
        select(HealthCheckResult)
        .where(HealthCheckResult.current_for(container))
        .order_by(HealthCheckResult.checked_at.desc())
        .limit(limit)
    ).scalars()
    return list(reversed(list(rows)))


def _already_examined(db: Session, container_id: int, sample: MetricSample) -> bool:
    return (
        db.execute(
            select(Alert.id).where(Alert.container_id == container_id, Alert.detected_at == sample.collected_at).limit(1)
        ).first()
        is not None
    )


def detect_container(db: Session, container: Container) -> list[Alert]:
    if container.maintenance:
        return []
    settings = get_settings()
    history = max(16, settings.baseline_ready_samples + settings.zscore_m + 1)
    samples = _latest_samples(db, container, history)
    if not samples or _already_examined(db, container.id, samples[-1]):
        return []
    current = samples[-1]
    previous = samples[-2] if len(samples) > 1 else None
    checks = _latest_checks(db, container, history)
    # Health check de la même collecte que la mesure courante (même horodatage).
    current_check = checks[-1] if checks and checks[-1].checked_at == current.collected_at else None
    previous_check = (checks[-2] if len(checks) > 1 else None) if current_check else (checks[-1] if checks else None)

    alerts: list[Alert] = []
    hits = evaluate_rules(previous, current, previous_check, current_check)
    if previous and ((previous.state == "running" and current.state == "exited")
                     or any(h.code == "CONTAINER_RESTARTED" for h in hits)):
        # À la cadence la plus rapide (5 s), inclure aussi le relevé précédant la fenêtre.
        loop = repeated_failure(samples if history >= 62 else _latest_samples(db, container, 62))
        if loop:
            hits.append(loop)
    series = zscore.performance_series(samples, checks)
    if current.cpu_percent is not None and current.cpu_percent > rules.CPU_LIMIT:
        interval = read_preferences(db).collection_interval_seconds
        if any(s is current for s in rules.sustained_cpu(samples, series["cpu_percent"], lambda _: interval)):
            seconds = int(rules.CPU_DURATION.total_seconds())
            hits.append(rules.RuleHit(
                "cpu_percent", WARNING,
                f"CPU supérieur à {rules.CPU_LIMIT:g} % depuis au moins {seconds} s ({current.cpu_percent:g} %)",
                current.cpu_percent, {"cpu_limit": rules.CPU_LIMIT, "duration_seconds": seconds},
            ))
    for hit in hits:
        evidence = {**hit.evidence, "docker_id": container.docker_id}
        # Ne pas proposer de démarrer les services déjà éteints à la découverte.
        if (hit.code in ("CONTAINER_STOPPED", "CONTAINER_EXITED_NONZERO")
                and previous and previous.state == "running" and current.state == "exited"
                and container.is_remediation_allowed and container.application.environment.is_production):
            evidence["stopped_docker_id"] = container.docker_id
        alerts.append(
            Alert(
                container_id=container.id,
                detected_at=current.collected_at,
                detector="rule",
                code=hit.code,
                severity=hit.severity,
                message=f"{container.name} : {hit.message}"[:300],
                observed_value=hit.observed_value,
                low_confidence=False,
                evidence=evidence or None,
            )
        )

    for metric, values in series.items():
        z = zscore.evaluate_series(
            metric,
            values,
            settings.zscore_k,
            settings.zscore_m,
            settings.baseline_min_samples,
            settings.baseline_ready_samples,
        )
        if z is None:
            continue
        direction = "hausse" if z.zscore > 0 else "baisse"
        alerts.append(
            Alert(
                container_id=container.id,
                detected_at=current.collected_at,
                detector="zscore",
                code=metric,
                severity=WARNING,
                message=f"{container.name} : {direction} anormale de {zscore.LABELS[metric]} "
                f"({z.value:g}, médiane {z.median:g}, z = {z.zscore:.1f})"[:300],
                observed_value=z.value,
                zscore=z.zscore,
                baseline_state=z.baseline_state,
                low_confidence=z.baseline_state == zscore.LEARNING,
                evidence={
                    "docker_id": container.docker_id,
                    "k": settings.zscore_k,
                    "m": settings.zscore_m,
                    "window": z.window,
                    **({"min_latency_ms": zscore.MIN_LATENCY_MS} if metric == "latency_ms" else {}),
                    "baseline_median": z.median,
                    "baseline_mad": z.mad,
                    "baseline_size": z.baseline_size,
                },
            )
        )
    return alerts


def detect_once(db: Session, containers: Optional[list[Container]] = None) -> DetectionSummary:
    summary = DetectionSummary()
    incidents = set()
    for container in containers if containers is not None else monitored_containers(db):
        summary.containers += 1
        for alert in detect_container(db, container):
            db.add(alert)
            db.flush()
            summary.alerts += 1
            if alert.code == "cpu_percent" and alert.detector == "zscore":
                continue  # Avertissement statistique seul, sans incident ni réparation.
            incident = attach_alert(db, alert, container.application_id)
            if alert.code == REPEATED_FAILURE:
                incident.title = alert.message[:200]
            incidents.add(incident.id)
    db.commit()
    summary.incidents = len(incidents)
    if summary.alerts:
        logger.info("Détection : %s", summary)
    return summary

