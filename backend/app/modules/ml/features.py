"""Caractéristiques et étiquettes du jeu de données (cahier §5.7, §7.3, §7.4).

Une ligne = une fenêtre glissante de 2 minutes qui se termine à chaque collecte
de lab-api (toutes les 15 s). Les caractéristiques décrivent lab-api, son health
check et sa dépendance lab-db ; les z-scores robustes comparent la fenêtre aux
30 minutes qui la précèdent. Rien ne dépend de l'étiquette : l'étiquette vient
des horaires du Chaos Lab et des interventions réellement exécutées sur la cible.

Étiquetage d'une fenêtre se terminant à t :
- panne P si  début(P) + 30 s ≤ t ≤ fin(P)  et avant toute intervention sur la cible ;
- NORMAL si la fenêtre ne touche aucune panne, ni sa phase de retour à la normale
  (jusqu'à 2 min après le rétablissement) ;
- sinon la fenêtre est ignorée (transition ambiguë).
Le groupe (run-<id> ou normal-<bloc de 10 min>) sert au découpage sans fuite :
les fenêtres d'une même panne restent du même côté entraînement / test.
"""
import bisect
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

WINDOW = timedelta(seconds=120)
BASELINE = timedelta(minutes=30)
ONSET = timedelta(seconds=30)
SETTLE = timedelta(seconds=120)
NORMAL_BLOCK_SECONDS = 600
MIN_WINDOW_SAMPLES = 4
MIN_BASELINE_SAMPLES = 20
Z_CLIP = 50.0
# Plancher de la MAD par métrique : une série parfaitement plate ne donne pas un z infini.
MAD_FLOOR = {"cpu": 0.5, "mem": 0.5, "log_error": 0.5, "latency": 5.0}

FEATURES = [
    "api_running_ratio",
    "api_cpu_mean",
    "api_cpu_max",
    "api_mem_pct_mean",
    "api_mem_pct_max",
    "api_mem_slope_pct_per_min",
    "api_stats_missing_ratio",
    "api_restart_delta",
    "api_exit_nonzero",
    "api_oom_killed",
    "api_log_error",
    "api_log_exception",
    "api_log_connection_refused",
    "api_log_timeout",
    "api_collect_error_ratio",
    "hc_fail_ratio",
    "hc_unreachable_ratio",
    "hc_dependency_down_ratio",
    "hc_latency_mean",
    "hc_latency_max",
    "db_running_ratio",
    "db_cpu_mean",
    "db_mem_pct_mean",
    "db_exit_nonzero",
    "z_api_cpu",
    "z_api_mem",
    "z_api_log_error",
    "z_hc_latency",
]
META_COLUMNS = ["window_end", "label", "group", "run_id", "scenario_code"]
COLUMNS = META_COLUMNS + FEATURES


@dataclass(frozen=True)
class Sample:
    t: datetime
    status: str
    state: Optional[str] = None
    restart_count: Optional[int] = None
    exit_code: Optional[int] = None
    oom_killed: Optional[bool] = None
    cpu: Optional[float] = None
    mem_pct: Optional[float] = None
    log_error: Optional[int] = None
    log_exception: Optional[int] = None
    log_connection_refused: Optional[int] = None
    log_timeout: Optional[int] = None


@dataclass(frozen=True)
class Check:
    t: datetime
    success: bool
    status_code: Optional[int] = None
    latency_ms: Optional[float] = None
    dependency_down: bool = False


@dataclass(frozen=True)
class Fault:
    run_id: int
    label: str
    scenario_code: str
    start: datetime
    end: Optional[datetime]
    recovered: Optional[datetime]
    completed: bool
    intervention_at: Optional[datetime] = None
    service_recovered_at: Optional[datetime] = None

    @property
    def effective_end(self) -> Optional[datetime]:
        """Borne de la panne pour le rejeu, sans raccourcir la période de stabilisation."""
        if self.end is None:
            return None
        return min(t for t in (self.end, self.service_recovered_at, self.recovered) if t is not None)

    @property
    def blocked_until(self) -> datetime:
        """Fin de la zone exclue du NORMAL : rétablissement + 2 min.

        Une panne jamais clôturée (campagne interrompue) bloque sans limite : rien ne prouve
        que le service s'est rétabli ensuite.
        """
        last = self.recovered or self.end
        if self.end and last < self.end:
            last = self.end
        return last + SETTLE if last else datetime.max.replace(tzinfo=timezone.utc)


# --- outils numériques -----------------------------------------------------------------


def _values(items, attr: str) -> list[float]:
    return [float(v) for v in (getattr(i, attr) for i in items) if v is not None]


def _mean(values: list[float]) -> Optional[float]:
    return round(statistics.fmean(values), 4) if values else None


def _max(values: list[float]) -> Optional[float]:
    return round(max(values), 4) if values else None


def _sum(values: list[float]) -> Optional[float]:
    return float(sum(values)) if values else None


def _ratio(items, predicate) -> Optional[float]:
    return round(sum(1 for i in items if predicate(i)) / len(items), 4) if items else None


def _slope_per_minute(points: list[tuple[datetime, float]]) -> Optional[float]:
    if len(points) < 2:
        return None
    t0 = points[0][0]
    xs = [(t - t0).total_seconds() / 60 for t, _ in points]
    ys = [y for _, y in points]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return None
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom, 4)


def robust_stats(baseline: list[float], mad_floor: float) -> tuple[float, float]:
    """Médiane et MAD de la baseline (MAD bornée par un plancher)."""
    median = statistics.median(baseline)
    return median, max(statistics.median(abs(x - median) for x in baseline), mad_floor)


def z_from_stats(value: float, median: float, mad: float) -> float:
    z = 0.6745 * (value - median) / mad
    return round(max(-Z_CLIP, min(Z_CLIP, z)), 4)


def robust_z(value: Optional[float], baseline: list[float], mad_floor: float) -> Optional[float]:
    """z_r = 0,6745 × (x − médiane) / MAD (cahier §5.5), MAD bornée par un plancher, |z| ≤ 50."""
    if value is None or len(baseline) < MIN_BASELINE_SAMPLES:
        return None
    return z_from_stats(value, *robust_stats(baseline, mad_floor))


class _Series:
    """Accès par intervalle de temps à une liste triée."""

    def __init__(self, items):
        self.items = sorted(items, key=lambda i: i.t)
        self.times = [i.t for i in self.items]

    def between(self, start: datetime, end: datetime) -> list:
        """Éléments avec start < t ≤ end."""
        return self.items[bisect.bisect_right(self.times, start): bisect.bisect_right(self.times, end)]


# --- caractéristiques ------------------------------------------------------------------


def window_features(api: list[Sample], checks: list[Check], db: list[Sample]) -> dict[str, Optional[float]]:
    running = [s for s in api if s.state == "running"]
    restarts = _values(api, "restart_count")
    return {
        "api_running_ratio": _ratio(api, lambda s: s.state == "running"),
        "api_cpu_mean": _mean(_values(api, "cpu")),
        "api_cpu_max": _max(_values(api, "cpu")),
        "api_mem_pct_mean": _mean(_values(api, "mem_pct")),
        "api_mem_pct_max": _max(_values(api, "mem_pct")),
        "api_mem_slope_pct_per_min": _slope_per_minute([(s.t, s.mem_pct) for s in api if s.mem_pct is not None]),
        "api_stats_missing_ratio": _ratio(running, lambda s: s.cpu is None) if running else 1.0,
        "api_restart_delta": (max(restarts) - min(restarts)) if restarts else None,
        "api_exit_nonzero": float(any(s.state != "running" and s.exit_code not in (None, 0) for s in api)),
        "api_oom_killed": float(any(bool(s.oom_killed) for s in api)),
        "api_log_error": _sum(_values(api, "log_error")),
        "api_log_exception": _sum(_values(api, "log_exception")),
        "api_log_connection_refused": _sum(_values(api, "log_connection_refused")),
        "api_log_timeout": _sum(_values(api, "log_timeout")),
        "api_collect_error_ratio": _ratio(api, lambda s: s.status != "ok"),
        "hc_fail_ratio": _ratio(checks, lambda c: not c.success),
        "hc_unreachable_ratio": _ratio(checks, lambda c: c.status_code is None),
        "hc_dependency_down_ratio": _ratio(checks, lambda c: c.dependency_down),
        "hc_latency_mean": _mean(_values(checks, "latency_ms")),
        "hc_latency_max": _max(_values(checks, "latency_ms")),
        "db_running_ratio": _ratio(db, lambda s: s.state == "running"),
        "db_cpu_mean": _mean(_values(db, "cpu")),
        "db_mem_pct_mean": _mean(_values(db, "mem_pct")),
        "db_exit_nonzero": float(any(s.state != "running" and s.exit_code not in (None, 0) for s in db)) if db else None,
    }


def z_features(window: dict, api_base: list[Sample], checks_base: list[Check]) -> dict[str, Optional[float]]:
    return {
        "z_api_cpu": robust_z(window["api_cpu_mean"], _values(api_base, "cpu"), MAD_FLOOR["cpu"]),
        "z_api_mem": robust_z(window["api_mem_pct_mean"], _values(api_base, "mem_pct"), MAD_FLOOR["mem"]),
        "z_api_log_error": robust_z(
            # Comparaison par mesure : somme de la fenêtre ramenée à une collecte.
            (window["api_log_error"] / max(1, window["_api_count"])) if window["api_log_error"] is not None else None,
            _values(api_base, "log_error"),
            MAD_FLOOR["log_error"],
        ),
        "z_hc_latency": robust_z(window["hc_latency_mean"], _values(checks_base, "latency_ms"), MAD_FLOOR["latency"]),
    }


# --- étiquettes ------------------------------------------------------------------------


def label_window(window_start: datetime, t: datetime, faults: list[Fault]) -> Optional[tuple[str, str, Optional[Fault]]]:
    for fault in faults:
        if not fault.completed or fault.end is None or not fault.start + ONSET <= t <= fault.end:
            continue
        # La mesure à l'instant de l'action est déjà ambiguë.
        cutoffs = (fault.intervention_at, fault.service_recovered_at, fault.recovered)
        if all(limit is None or t < limit for limit in cutoffs):
            return fault.label, f"run-{fault.run_id}", fault
    for fault in faults:
        if window_start < fault.blocked_until and t > fault.start:
            return None  # transition : ni panne nette, ni normal
    block = int(t.timestamp() // NORMAL_BLOCK_SECONDS)
    return "NORMAL", f"normal-{block}", None


def features_at(t: datetime, api: _Series, db: _Series, hc: _Series) -> Optional[dict[str, Optional[float]]]:
    """Caractéristiques de la fenêtre qui se termine à t (None s'il manque des mesures).

    Même calcul pour l'entraînement (jeu de données) et le diagnostic en ligne.
    """
    start = t - WINDOW
    window_api = api.between(start, t)
    if len(window_api) < MIN_WINDOW_SAMPLES:
        return None
    window = window_features(window_api, hc.between(start, t), db.between(start, t))
    window["_api_count"] = len(window_api)
    window.update(z_features(window, api.between(start - BASELINE, start), hc.between(start - BASELINE, start)))
    del window["_api_count"]
    return window


def latest_features(
    api_samples: list[Sample], db_samples: list[Sample], checks: list[Check]
) -> Optional[dict[str, Optional[float]]]:
    """Caractéristiques à la dernière mesure de l'API (diagnostic d'un incident en cours)."""
    api = _Series(api_samples)
    if not api.times:
        return None
    return features_at(api.times[-1], api, _Series(db_samples), _Series(checks))


def build_rows(
    api_samples: list[Sample],
    db_samples: list[Sample],
    checks: list[Check],
    faults: list[Fault],
    *,
    include_features: bool = True,
) -> list[dict]:
    """Même sélection pour l'aperçu et le CSV. Seul l'export calcule les valeurs des indicateurs."""
    api, db, hc = _Series(api_samples), _Series(db_samples), _Series(checks)
    rows = []
    for t in api.times:
        start = t - WINDOW
        labelled = label_window(start, t, faults)
        if labelled is None:
            continue
        if not include_features and len(api.between(start, t)) < MIN_WINDOW_SAMPLES:
            continue
        window = features_at(t, api, db, hc) if include_features else {}
        if window is None:
            continue
        label, group, fault = labelled
        if fault is None and any(s.state != "running" for s in api.between(start, t) + db.between(start, t)):
            continue  # conteneur arrêté hors panne injectée (lab éteint) : pas un fonctionnement normal
        rows.append(
            {
                "window_end": t.isoformat(),
                "label": label,
                "group": group,
                "run_id": fault.run_id if fault else None,
                "scenario_code": fault.scenario_code if fault else None,
                **window,
            }
        )
    return rows
