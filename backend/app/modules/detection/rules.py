"""Règles de détection : faits observés (cahier §5.5).

Chaque règle compare la dernière mesure à la précédente et ne se déclenche
qu'au changement d'état (conteneur qui s'arrête, dépendance qui tombe…) :
une panne qui dure ne produit pas une alerte toutes les 15 secondes.
"""
from dataclasses import dataclass, field
from typing import Any, Optional

from app.database.models import HealthCheckResult, MetricSample

CRITICAL = "critical"
WARNING = "warning"


@dataclass(frozen=True)
class RuleHit:
    code: str
    severity: str
    message: str
    observed_value: Optional[float] = None
    evidence: dict[str, Any] = field(default_factory=dict)


def _down_dependencies(check: Optional[HealthCheckResult]) -> set[str]:
    if check is None or not check.dependencies:
        return set()
    return {name for name, state in check.dependencies.items() if str(state).lower() != "up"}


def _unreachable(check: Optional[HealthCheckResult]) -> bool:
    return check is not None and check.status_code is None


def _http_error(check: Optional[HealthCheckResult]) -> bool:
    return check is not None and check.status_code is not None and not check.success


def evaluate_rules(
    previous: Optional[MetricSample],
    current: MetricSample,
    previous_check: Optional[HealthCheckResult] = None,
    current_check: Optional[HealthCheckResult] = None,
) -> list[RuleHit]:
    hits: list[RuleHit] = []

    was_running = previous is None or previous.state in (None, "running")
    if current.state not in (None, "running") and was_running:
        nonzero = current.exit_code not in (None, 0)
        hits.append(
            RuleHit(
                code="CONTAINER_EXITED_NONZERO" if nonzero else "CONTAINER_STOPPED",
                severity=CRITICAL,
                message=f"Conteneur {current.state} (code de sortie {current.exit_code})",
                observed_value=float(current.exit_code) if current.exit_code is not None else None,
                evidence={"state": current.state, "exit_code": current.exit_code},
            )
        )

    if current.oom_killed and not (previous and previous.oom_killed):
        hits.append(RuleHit("OOM_KILLED", CRITICAL, "Conteneur tué par manque de mémoire (OOMKilled)"))

    if (
        previous is not None
        and previous.restart_count is not None
        and current.restart_count is not None
        and current.restart_count > previous.restart_count
    ):
        hits.append(
            RuleHit(
                "CONTAINER_RESTARTED",
                WARNING,
                f"Nouveau redémarrage ({previous.restart_count} → {current.restart_count})",
                observed_value=float(current.restart_count),
            )
        )

    if current.health == "unhealthy" and not (previous and previous.health == "unhealthy"):
        hits.append(RuleHit("CONTAINER_UNHEALTHY", CRITICAL, "Health check Docker : unhealthy"))

    if current_check is not None:
        if _unreachable(current_check) and not _unreachable(previous_check):
            hits.append(
                RuleHit(
                    "ENDPOINT_UNREACHABLE",
                    CRITICAL,
                    "Endpoint de santé injoignable",
                    evidence={"url": current_check.url, "error": current_check.error},
                )
            )
        elif _http_error(current_check) and not _http_error(previous_check):
            hits.append(
                RuleHit(
                    "HTTP_ERROR",
                    WARNING,
                    f"Health check HTTP {current_check.status_code}",
                    observed_value=float(current_check.status_code),
                    evidence={"url": current_check.url, "status_code": current_check.status_code},
                )
            )
        newly_down = _down_dependencies(current_check) - _down_dependencies(previous_check)
        if newly_down:
            hits.append(
                RuleHit(
                    "DEPENDENCY_DOWN",
                    CRITICAL,
                    "Dépendance injoignable : " + ", ".join(sorted(newly_down)),
                    evidence={"dependencies": current_check.dependencies},
                )
            )
    return hits
