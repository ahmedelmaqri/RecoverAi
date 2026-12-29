"""Évaluation de la détection par événement (cahier §7.2, §7.5) — hypothèse H1.

On rejoue hors ligne, mesure par mesure, deux détecteurs sur la série brute du lab :
- B1, seuils fixes : CPU > 90 %, RAM > 90 %, HTTP ≠ 200 ;
- RecoverAI : les mêmes règles et le même z-score robuste qu'en production
  (app.modules.detection), avec k et m réglés sur la validation.

Chaque alerte est datée. Vrai positif : une panne avec au moins une alerte entre
son début et 60 s après sa fin. Faux négatif : une panne sans alerte. Faux
positif : une alerte hors de toute panne. On ne compte que les périodes du jeu
évalué (pannes et blocs normaux de ce jeu, d'après le découpage figé).
"""
import csv
import json
import statistics
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from app.database.models import HealthCheckResult, MetricSample
from app.modules.chaos import catalog
from app.modules.detection import zscore
from app.modules.detection.rules import evaluate_rules, sustained_cpu
from app.modules.ml import features as F

TP_GRACE = timedelta(seconds=60)
K_GRID = (2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0)
M_GRID = (1, 2, 3, 4)
FIXED_CPU = 90.0
FIXED_MEMORY = 90.0


@dataclass(frozen=True)
class TimedAlert:
    t: datetime
    container: str
    code: str


@dataclass
class Timeline:
    samples: dict[str, list[MetricSample]]  # service → mesures triées
    checks: list[HealthCheckResult]  # health checks de lab-api, triés
    faults: list[F.Fault]
    interval_seconds: float
    collection_history: list[dict] = field(default_factory=list)


def interval_at(t: datetime, history: list[dict], default: float) -> float:
    if not history:
        return default
    index = bisect_right(history, t, key=lambda change: datetime.fromisoformat(change["at"]))
    return history[index - 1]["after"] if index else history[0]["before"]


def _parse_t(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _num(value: str, cast=float):
    return None if value in ("", None) else cast(float(value)) if cast is int else cast(value)


def _bool(value: str) -> Optional[bool]:
    return None if value in ("", None) else value in ("True", "true", "1")


def load_timeline(samples_csv: Path, checks_csv: Path, faults_csv: Path, interval_seconds: float) -> Timeline:
    samples: dict[str, list[MetricSample]] = {}
    with samples_csv.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            samples.setdefault(row["container"], []).append(
                MetricSample(
                    collected_at=_parse_t(row["t"]),
                    status=row["status"],
                    state=row["state"] or None,
                    health=row["health"] or None,
                    restart_count=_num(row["restart_count"], int),
                    exit_code=_num(row["exit_code"], int),
                    oom_killed=_bool(row["oom_killed"]),
                    cpu_percent=_num(row["cpu_percent"]),
                    memory_percent=_num(row["memory_percent"]),
                    log_error_count=_num(row["log_error_count"], int),
                    log_exception_count=_num(row["log_exception_count"], int),
                    log_connection_refused_count=_num(row["log_connection_refused_count"], int),
                    log_timeout_count=_num(row["log_timeout_count"], int),
                )
            )
    checks = []
    with checks_csv.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            checks.append(
                HealthCheckResult(
                    checked_at=_parse_t(row["t"]),
                    url=row["url"],
                    success=_bool(row["success"]),
                    status_code=_num(row["status_code"], int),
                    latency_ms=_num(row["latency_ms"]),
                    dependencies=json.loads(row["dependencies"]) if row["dependencies"] else None,
                    error=row["error"] or None,
                )
            )
    faults = []
    with faults_csv.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            faults.append(
                F.Fault(
                    run_id=int(row["run_id"]),
                    label=row["label"],
                    scenario_code=row["scenario_code"],
                    start=_parse_t(row["start"]),
                    end=_parse_t(row["end"]) if row["end"] else None,
                    recovered=_parse_t(row["recovered"]) if row["recovered"] else None,
                    completed=_bool(row["completed"]) is True,
                    intervention_at=_parse_t(row["intervention_at"]) if row.get("intervention_at") else None,
                    service_recovered_at=(
                        _parse_t(row["service_recovered_at"]) if row.get("service_recovered_at") else None
                    ),
                )
            )
    for series in samples.values():
        series.sort(key=lambda s: s.collected_at)
    checks.sort(key=lambda c: c.checked_at)
    return Timeline(samples, checks, faults, interval_seconds)


# --- rejeu des détecteurs ----------------------------------------------------------


def _checks_by_time(checks: list[HealthCheckResult]) -> dict[datetime, HealthCheckResult]:
    return {c.checked_at: c for c in checks}


def _rising(times: list[datetime], flags: list[bool], container: str, code: str) -> list[TimedAlert]:
    return [TimedAlert(t, container, code) for i, (t, flag) in enumerate(zip(times, flags)) if flag and (i == 0 or not flags[i - 1])]


def fixed_threshold_alerts(timeline: Timeline) -> list[TimedAlert]:
    """B1 : CPU > 90 %, RAM > 90 %, HTTP ≠ 200 (alerte au franchissement du seuil)."""
    alerts: list[TimedAlert] = []
    for service, series in timeline.samples.items():
        times = [s.collected_at for s in series]
        alerts += _rising(times, [(s.cpu_percent or 0) > FIXED_CPU for s in series], service, "CPU_GT_90")
        alerts += _rising(times, [(s.memory_percent or 0) > FIXED_MEMORY for s in series], service, "RAM_GT_90")
    check_times = [c.checked_at for c in timeline.checks]
    alerts += _rising(check_times, [c.status_code != 200 for c in timeline.checks], catalog.API_SERVICE, "HTTP_NOT_200")
    return sorted(alerts, key=lambda a: a.t)


def rule_alerts(timeline: Timeline) -> list[TimedAlert]:
    """Règles de production (faits observés), indépendantes de k et m."""
    alerts: list[TimedAlert] = []
    by_time = _checks_by_time(timeline.checks)
    for service, series in timeline.samples.items():
        cpu = zscore.performance_series(series, [])["cpu_percent"]
        alerts.extend(TimedAlert(s.collected_at, service, "cpu_percent") for s in sustained_cpu(
            series, cpu, lambda t: interval_at(t, timeline.collection_history, timeline.interval_seconds)
        ))
        previous, previous_check = None, None
        for sample in series:
            check = by_time.get(sample.collected_at) if service == catalog.API_SERVICE else None
            for hit in evaluate_rules(previous, sample, previous_check, check):
                alerts.append(TimedAlert(sample.collected_at, service, hit.code))
            previous = sample
            if check is not None:
                previous_check = check
    return alerts


class ZScoreReplay:
    """Pré-calcule les z-scores (une fois par m) pour tester rapidement chaque k."""

    def __init__(self, timeline: Timeline, min_samples: int, ready_samples: int):
        self.timeline = timeline
        self.min_samples = min_samples
        self.ready_samples = ready_samples
        self._cache: dict[int, list[tuple[datetime, str, str, list[float]]]] = {}

    def _series(self):
        for service, series in self.timeline.samples.items():
            times = [s.collected_at for s in series]
            checks = self.timeline.checks if service == catalog.API_SERVICE else []
            for metric, values in zscore.performance_series(series, checks).items():
                if metric != "latency_ms" or checks:
                    yield service, metric, times, values

    def scores(self, m: int):
        if m not in self._cache:
            computed = []
            history = self.ready_samples + m + 1
            for service, metric, times, values in self._series():
                for i in range(len(values)):
                    window = zscore.window_scores(
                        metric, values[max(0, i + 1 - history): i + 1], m, self.min_samples, self.ready_samples
                    )
                    if window is not None:
                        computed.append((times[i], service, metric, window.z))
            self._cache[m] = computed
        return self._cache[m]

    def alerts(self, k: float, m: int) -> list[TimedAlert]:
        return [TimedAlert(t, service, metric) for t, service, metric, z in self.scores(m) if zscore.fires(z, k)]


# --- métriques par événement -------------------------------------------------------


@dataclass
class DetectionMetrics:
    tp: int = 0
    fn: int = 0
    fp: int = 0
    normal_hours: float = 0.0
    detection_delays: list[float] = field(default_factory=list)
    missed: list[int] = field(default_factory=list)

    @property
    def precision(self) -> Optional[float]:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> Optional[float]:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> Optional[float]:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p and r else 0.0

    @property
    def false_alerts_per_hour(self) -> Optional[float]:
        return self.fp / self.normal_hours if self.normal_hours else None

    @property
    def mttd_seconds(self) -> Optional[float]:
        return statistics.fmean(self.detection_delays) if self.detection_delays else None

    def as_dict(self) -> dict:
        def r(x):
            return round(x, 4) if isinstance(x, float) else x

        return {
            "tp": self.tp, "fn": self.fn, "fp": self.fp,
            "precision": r(self.precision), "recall": r(self.recall), "f1": r(self.f1),
            "normal_hours": round(self.normal_hours, 2),
            "false_alerts_per_hour": r(self.false_alerts_per_hour),
            "mttd_seconds": r(self.mttd_seconds),
            "missed_runs": self.missed,
        }


def h1_met(ours: DetectionMetrics, b1: DetectionMetrics) -> bool:
    """Comparer les scores avant l'arrondi du rapport."""
    return (ours.f1 or 0) > (b1.f1 or 0) and ours.fp < b1.fp


def fault_segment_end(fault: F.Fault) -> datetime:
    return fault.blocked_until


def normal_group(t: datetime) -> str:
    return f"normal-{int(t.timestamp() // F.NORMAL_BLOCK_SECONDS)}"


def owner_group(t: datetime, faults: list[F.Fault]) -> Optional[str]:
    """Groupe du découpage auquel appartient l'instant t (panne en cours / retour à la normale, ou bloc normal)."""
    for fault in faults:
        if fault.start <= t <= fault_segment_end(fault):
            return f"run-{fault.run_id}"
    return normal_group(t)


def evaluate(alerts: list[TimedAlert], timeline: Timeline, split: dict[str, str], subset: set[str]) -> DetectionMetrics:
    metrics = DetectionMetrics()
    faults = [f for f in timeline.faults if f.completed and f.end is not None]
    alert_times = sorted(a.t for a in alerts)

    for fault in faults:
        if split.get(f"run-{fault.run_id}") not in subset:
            continue
        lo = bisect_right(alert_times, fault.start - timedelta(microseconds=1))
        hi = bisect_right(alert_times, fault.effective_end + TP_GRACE)
        if hi > lo:
            metrics.tp += 1
            metrics.detection_delays.append((alert_times[lo] - fault.start).total_seconds())
        else:
            metrics.fn += 1
            metrics.missed.append(fault.run_id)

    all_faults = timeline.faults
    intervals = [(f.start, f.effective_end + TP_GRACE) for f in all_faults if f.end is not None]
    for t in alert_times:
        group = owner_group(t, all_faults)
        if split.get(group) not in subset:
            continue
        if any(start <= t <= end for start, end in intervals):
            continue
        metrics.fp += 1

    api_times = [s.collected_at for s in timeline.samples.get(catalog.API_SERVICE, [])]
    normal_seconds = sum(
        interval_at(t, timeline.collection_history, timeline.interval_seconds)
        for t in api_times
        if not any(f.start <= t <= fault_segment_end(f) for f in all_faults) and split.get(normal_group(t)) in subset
    )
    metrics.normal_hours = normal_seconds / 3600
    return metrics


def tune(
    replay: ZScoreReplay, rules: list[TimedAlert], timeline: Timeline, split: dict[str, str]
) -> tuple[float, int, list[dict]]:
    """Choisit k et m qui maximisent le F1 sur la validation (jamais sur le test)."""
    grid = []
    for m in M_GRID:
        for k in K_GRID:
            result = evaluate(rules + replay.alerts(k, m), timeline, split, {"validation"})
            grid.append({"k": k, "m": m, **result.as_dict()})
    best = max(grid, key=lambda g: (g["f1"] or 0, -(g["fp"] or 0), g["k"]))
    return best["k"], best["m"], grid
