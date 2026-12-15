"""Z-score robuste par conteneur et par métrique (cahier §5.5).

z_r = 0,6745 × (x − médiane) / MAD. Une anomalie est signalée quand |z_r| > k
sur m mesures consécutives ; l'alerte n'est émise qu'au moment où la condition
devient vraie. La baseline est faite des mesures qui précèdent la fenêtre
(au plus `baseline_ready_samples`) et passe par trois états :
Collecting (aucune décision), Learning (alerte « faible fiabilité »), Ready.
"""
import statistics
from dataclasses import dataclass
from typing import Optional

from app.modules.ml.features import MAD_FLOOR, robust_z

COLLECTING = "collecting"
LEARNING = "learning"
READY = "ready"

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
    window: list[float]


def baseline_state(size: int, min_samples: int, ready_samples: int) -> str:
    if size < min_samples:
        return COLLECTING
    return READY if size >= ready_samples else LEARNING


def evaluate_series(
    metric: str,
    values: list[Optional[float]],
    k: float,
    m: int,
    min_samples: int,
    ready_samples: int,
) -> Optional[ZHit]:
    """`values` : la série complète, la plus récente en dernier (NULL = mesure manquante)."""
    if len(values) < m + 1 or any(v is None for v in values[-(m + 1):]):
        return None
    recent = [float(v) for v in values[-(m + 1):]]
    baseline = [float(v) for v in values[-(m + 1 + ready_samples): -(m + 1)] if v is not None]
    state = baseline_state(len(baseline), min_samples, ready_samples)
    if state == COLLECTING:
        return None
    floor = METRICS[metric]
    z = [robust_z(v, baseline, floor) for v in recent]
    if any(value is None for value in z):
        return None
    anomalous = [abs(value) > k for value in z]
    # Déclenchement au front montant : les m dernières sont anormales, mais pas la fenêtre précédente.
    if not all(anomalous[1:]) or all(anomalous[:-1]):
        return None
    median = round(statistics.median(baseline), 4)
    return ZHit(metric, recent[-1], z[-1], state, len(baseline), median, recent[1:])
