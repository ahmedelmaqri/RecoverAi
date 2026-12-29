"""Z-score robuste par conteneur et par métrique (cahier §5.5).

z_r = 0,6745 × (x − médiane) / MAD. Une anomalie est signalée quand |z_r| > k
sur m mesures consécutives (hausse seule dès 100 ms pour la latence et 40 % pour le CPU).
L'alerte n'est émise qu'au moment où la condition
devient vraie. La baseline est faite des mesures qui précèdent la fenêtre
(au plus `baseline_ready_samples`) et passe par trois états :
Collecting (aucune décision), Learning (alerte « faible fiabilité »), Ready.
"""
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from app.database.models import HealthCheckResult, MetricSample
from app.modules.ml.features import MAD_FLOOR, MIN_BASELINE_SAMPLES, robust_stats, z_from_stats

COLLECTING = "collecting"
LEARNING = "learning"
READY = "ready"

MIN_CPU_WARNING = 40.0
MIN_LATENCY_MS = 100.0
STARTUP_GRACE = timedelta(seconds=30)


def performance_series(samples: list[MetricSample], checks: list[HealthCheckResult]) -> dict[str, list]:
    """Même chronologie en ligne et en rejeu. Les règles critiques restent indépendantes."""
    by_time = {c.checked_at: c for c in checks}
    values = {metric: [] for metric in METRICS}
    previous = None
    grace_until = None
    for sample in samples:
        if previous is not None and sample.state == "running" and (
            previous.state not in (None, "running")
            or (sample.health == "starting" and previous.health != "starting")
            or (previous.restart_count is not None and sample.restart_count is not None
                and sample.restart_count > previous.restart_count)
        ):
            grace_until = sample.collected_at + STARTUP_GRACE
        warming = grace_until is not None and sample.collected_at < grace_until
        check = by_time.get(sample.collected_at)
        values["latency_ms"].append(check.latency_ms if check and check.success and not warming else None)
        for metric in ("cpu_percent", "memory_percent"):
            values[metric].append(None if warming else getattr(sample, metric))
        values["log_error_count"].append(sample.log_error_count)
        previous = sample
    return values


# Métrique surveillée → plancher de MAD (mêmes valeurs que le jeu de données).
METRICS = {
    "cpu_percent": MAD_FLOOR["cpu"],
    "memory_percent": MAD_FLOOR["mem"],
    "log_error_count": MAD_FLOOR["log_error"],
    "latency_ms": MAD_FLOOR["latency"],
}
LABELS = {
    "cpu_percent": "CPU",
    "memory_percent": "mémoire",
    "log_error_count": "erreurs dans les logs",
    "latency_ms": "latence du health check",
}


@dataclass(frozen=True)
class ZHit:
    metric: str
    value: float
    zscore: float
    baseline_state: str
    baseline_size: int
    median: float
    mad: float
    window: list[float]


def baseline_state(size: int, min_samples: int, ready_samples: int) -> str:
    if size < min_samples:
        return COLLECTING
    return READY if size >= ready_samples else LEARNING


@dataclass(frozen=True)
class WindowScores:
    """z-scores des m + 1 dernières mesures face à la baseline qui les précède."""

    state: str
    z: list[float]
    recent: list[float]
    median: float
    mad: float
    baseline_size: int


def window_scores(
    metric: str, values: list[Optional[float]], m: int, min_samples: int, ready_samples: int
) -> Optional[WindowScores]:
    """`values` : la série complète, la plus récente en dernier (NULL = mesure manquante)."""
    if len(values) < m + 1 or any(v is None for v in values[-m:]):
        return None
    baseline = [float(v) for v in values[-(m + 1 + ready_samples): -(m + 1)] if v is not None]
    state = baseline_state(len(baseline), min_samples, ready_samples)
    if state == COLLECTING or len(baseline) < MIN_BASELINE_SAMPLES:
        return None
    median, mad = robust_stats(baseline, METRICS[metric])
    # Un trou avant les m mesures valides interrompt la série précédente.
    recent = [median if v is None else float(v) for v in values[-(m + 1):]]
    z = [z_from_stats(v, median, mad) for v in recent]
    if metric == "cpu_percent":
        z = [score if value >= MIN_CPU_WARNING and score > 0 else 0.0 for value, score in zip(recent, z)]
    if metric == "latency_ms":
        # Appliquer le plancher avant la recherche du front, y compris au point précédent.
        z = [score if value >= MIN_LATENCY_MS and score > 0 else 0.0 for value, score in zip(recent, z)]
    return WindowScores(state, z, recent, median, mad, len(baseline))


def fires(z: list[float], k: float) -> bool:
    """Front montant : les m dernières mesures dépassent k, mais pas toute la fenêtre précédente."""
    anomalous = [abs(value) > k for value in z]
    return all(anomalous[1:]) and not all(anomalous[:-1])


def evaluate_series(
    metric: str,
    values: list[Optional[float]],
    k: float,
    m: int,
    min_samples: int,
    ready_samples: int,
) -> Optional[ZHit]:
    scores = window_scores(metric, values, m, min_samples, ready_samples)
    if scores is None or not fires(scores.z, k):
        return None
    return ZHit(metric, scores.recent[-1], scores.z[-1], scores.state, scores.baseline_size,
                scores.median, scores.mad, scores.recent[1:])
