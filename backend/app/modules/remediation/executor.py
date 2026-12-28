"""Exécution d'une remédiation et vérification du rétablissement (cahier §5.9, §5.10).

Tourne uniquement dans le worker de remédiation. Une action exécutée ne veut pas
dire que le service est rétabli : la vérification relit l'état réel, sans tenir
compte du résultat de l'action.
"""
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

import httpx
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictException
from app.database.models import Container, HealthCheckResult, MetricSample, RecoveryVerification, RemediationExecution
from app.integrations.docker import ContainerNotFoundError, DockerGateway, DockerUnavailableError
from app.integrations.docker.remediation import RemediationActuator, RemediationForbiddenError
from app.modules.audit import service as audit
from app.modules.detection import zscore
from app.modules.incidents import lifecycle
from app.modules.incidents.service import change_status
from app.modules.ml.features import BASELINE, MAD_FLOOR, robust_z
from app.modules.monitoring.collector import count_log_patterns, run_health_check
from app.modules.monitoring.endpoints import health_url
from app.modules.remediation import catalog, service, stops
from app.modules.remediation import statuses as S
from app.modules.settings.service import read_preferences

logger = logging.getLogger("recoverai.remediation")


@dataclass
class Clock:
    """Horloge et attente injectables (les tests n'attendent jamais pour de vrai)."""

    now: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))
    sleep: Callable[[float], None] = field(default=time.sleep)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _log(execution: RemediationExecution, clock: Clock, message: str) -> None:
    # Nouvelle liste : SQLAlchemy ne voit pas les modifications sur place d'un JSON.
    execution.logs = [*(execution.logs or []), {"at": clock.now().isoformat(timespec="seconds"), "message": message}]
    logger.info("Remédiation %s : %s", execution.id, message)


# --- vérification ---------------------------------------------------------------------


class RecoveryCheck:
    """Relevés successifs de l'état du service après l'action."""

    def __init__(
        self, db: Session, execution: RemediationExecution, gateway: DockerGateway, http: httpx.Client, clock: Clock
    ):
        self.gateway, self.http, self.clock = gateway, http, clock
        self.target: Container = execution.container
        containers = list(
            db.execute(
                select(Container).where(
                    Container.application_id == execution.incident.application_id, Container.state != "removed"
                )
            ).scalars()
        )
        # Le service vu par ses utilisateurs : l'API de l'application, sinon la cible elle-même.
        api = catalog.find_role(containers, catalog.API)
        self.service = api if api and api.is_monitored else self.target
        self.docker_stop = stops.source_id(execution) is not None
        self.execution_requires_http = execution.origin == S.ORIGIN_POLICY and (
            not self.docker_stop or db.scalar(select(HealthCheckResult.id).where(
                HealthCheckResult.container_id == self.service.id,
            ).limit(1)) is not None
        )
        self.baseline = self._baseline(db, _utc(execution.incident.detected_at))
        self.log_since = clock.now()

    def _baseline(self, db: Session, before: datetime) -> dict[str, list[float]]:
        """Mesures du service avant l'incident (au plus tard 2 min avant la première alerte)."""
        end = before - timedelta(minutes=2)
        rows = db.execute(
            select(MetricSample).where(
                MetricSample.container_id == self.service.id,
                MetricSample.collected_at >= end - BASELINE,
                MetricSample.collected_at < end,
            )
        ).scalars().all()
        return {
            "cpu": [r.cpu_percent for r in rows if r.cpu_percent is not None],
            "mem": [r.memory_percent for r in rows if r.memory_percent is not None],
        }

    def _container(self, container: Container) -> dict[str, Any]:
        info = self.gateway.inspect_container(container.docker_id)
        ok = info.state == "running" and info.health in (None, "healthy")
        return {"state": info.state, "health": info.health, "ok": ok}

    def _metrics(self) -> dict[str, Any]:
        """Hausse encore anormale par rapport à l'avant-panne ? Sans référence, le point n'est pas évalué."""
        usage = self.gateway.container_stats(self.service.docker_id)
        k = get_settings().zscore_k
        result: dict[str, Any] = {"cpu_percent": usage.cpu_percent, "memory_percent": usage.memory_percent}
        zs = {
            "cpu": robust_z(usage.cpu_percent, self.baseline["cpu"], MAD_FLOOR["cpu"]),
            "mem": robust_z(usage.memory_percent, self.baseline["mem"], MAD_FLOOR["mem"]),
        }
        result["zscores"] = zs
        known = [z for z in zs.values() if z is not None]
        result["ok"] = all(z <= k for z in known) if known else None
        return result

    def _new_errors(self) -> dict[str, Any]:
        since, self.log_since = self.log_since, self.clock.now()
        counts = count_log_patterns(self.gateway.container_logs(self.service.docker_id, since))
        return {"count": counts["log_error_count"], "ok": counts["log_error_count"] == 0}

    def _http(self) -> dict[str, Any]:
        url = health_url(self.service, self.gateway)
        if not url:
            if self.execution_requires_http:
                return {"ok": False, "error": "Sonde HTTP Docker indisponible"}
            return {"ok": None}
        check = run_health_check(self.service, url, self.http, self.clock.now())
        down = [name for name, state in (check.dependencies or {}).items() if str(state).lower() != "up"]
        return {"status_code": check.status_code, "error": check.error, "dependencies_down": down,
                "ok": check.success and not down}

    def poll(self) -> dict[str, Any]:
        """Un relevé complet. Un point illisible compte comme un échec, jamais comme un succès."""
        points: dict[str, Any] = {}
        steps: list[tuple[str, Callable[[], dict[str, Any]]]] = [("target", lambda: self._container(self.target))]
        if self.service.id != self.target.id:
            steps.append(("service", lambda: self._container(self.service)))
        steps += [("http", self._http), ("metrics", self._metrics), ("errors", self._new_errors)]
        for name, step in steps:
            try:
                points[name] = step()
            except Exception as exc:  # noqa: BLE001
                points[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
        return {
            "at": self.clock.now().isoformat(timespec="seconds"),
            "ok": all(point["ok"] is not False for point in points.values()),
            **points,
        }


def verify_recovery(checker: RecoveryCheck, clock: Clock, timeout: int) -> tuple[bool, list[dict[str, Any]]]:
    """Rétabli si N relevés d'affilée sont bons avant la fin du délai (60 s par défaut)."""
    settings = get_settings()
    deadline = clock.now() + timedelta(seconds=timeout)
    checks: list[dict[str, Any]] = []
    streak = 0
    while True:
        result = checker.poll()
        checks.append(result)
        streak = streak + 1 if result["ok"] else 0
        if streak >= settings.remediation_verify_successes:
            return True, checks
        remaining = (deadline - clock.now()).total_seconds()
        if remaining <= 0:
            return False, checks
        clock.sleep(min(settings.remediation_verify_poll_seconds, remaining))


def _manual_review(execution: RemediationExecution, gateway: DockerGateway, check: dict) -> str | None:
    if stops.source_id(execution) is not None and not (
        check["http"]["ok"] or check["target"]["health"] == "healthy"
    ):
        return "Conteneur démarré. Aucune sonde disponible pour confirmer le service, vérification manuelle requise."
    incident, container = execution.incident, execution.container
    # Même après un refus, une API saine ne prouve pas la reprise des autres conteneurs.
    for alert in stops.observed(incident):
        other = alert.container
        if other.id == container.id or not other.is_monitored:
            continue
        try:
            live = gateway.inspect_container(other.docker_id)
            if live.state == "running" and live.health in (None, "healthy"):
                continue
        except (ContainerNotFoundError, DockerUnavailableError):
            pass
        return f"Rétablissement de {other.name} non confirmé."
    return None


# --- exécution ------------------------------------------------------------------------


def _perform(
    db: Session, execution: RemediationExecution, spec: catalog.ActionSpec,
    gateway: DockerGateway, actuator: RemediationActuator, clock: Clock,
) -> Optional[str]:
    """Exécute l'action, avec un nombre limité de tentatives. Renvoie l'erreur, ou None."""
    operations = {
        catalog.START: actuator.start,
        catalog.RESTART: actuator.restart,
        catalog.STOP: actuator.stop,
    }
    error: Optional[str] = None
    for attempt in range(1, spec.max_attempts + 1):
        # La transition vers REMEDIATING et chaque tentative précédente sont validées en base.
        db.expire_all()
        incident, container = execution.incident, execution.container
        from_stop = stops.source_id(execution) is not None
        if attempt > 1 or from_stop:
            problems = service.check_preconditions(db, incident, spec, container, gateway, execution.id)
            if problems:
                return " ; ".join(problems)
        if from_stop or service.requires_approval(incident, catalog.risk_for(spec, container)):
            # ACTION_APPROVED peut aussi provenir d'une ancienne politique automatique.
            approval = execution.approval
            if (
                approval is None
                or approval.status != service.APPROVED
                or approval.decided_by_id is None
                or approval.decided_at is None
            ):
                return "La politique actuelle exige une approbation explicite de l'administrateur."
        execution.attempts = attempt
        if spec.code == catalog.HEALTH_CHECK:
            return None  # la vérification qui suit est le health check
        project = container.application.compose_project or ""
        try:
            operations[spec.code](container.docker_id, project, spec.timeout_seconds)
            return None
        except RemediationForbiddenError as exc:
            return str(exc)  # refus de sécurité : jamais retenté
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            _log(execution, clock, f"tentative {attempt}/{spec.max_attempts} échouée : {error}")
            if attempt < spec.max_attempts:
                db.commit()
                clock.sleep(2)
    return error


def _fail(db: Session, execution: RemediationExecution, status: str, reason: str, clock: Clock) -> RemediationExecution:
    execution.status = status
    execution.error = reason[:500]
    execution.finished_at = clock.now()
    _log(execution, clock, reason)
    audit.record(db, "remediation.failed", None, "remediation", execution.id, status=status, reason=reason[:500])
    service.back_to_investigation(db, execution.incident, f"{reason} — investigation manuelle recommandée")
    return execution


def execute(
    db: Session,
    execution_id: int,
    gateway: DockerGateway,
    actuator: RemediationActuator,
    http: httpx.Client,
    clock: Optional[Clock] = None,
) -> RemediationExecution:
    clock = clock or Clock()
    # Prise en charge atomique : une tâche livrée deux fois n'agit qu'une fois.
    claimed = db.execute(
        update(RemediationExecution)
        .where(
            RemediationExecution.id == execution_id,
            RemediationExecution.status == S.ACTION_APPROVED,
            RemediationExecution.started_at.is_(None),
        )
        .values(started_at=clock.now())
        .execution_options(synchronize_session=False)
    ).rowcount
    db.commit()
    db.expire_all()
    execution = service.get_execution(db, execution_id)
    if not claimed:
        logger.warning("Remédiation %s ignorée (déjà %s).", execution_id, execution.status)
        return execution

    spec = catalog.ACTIONS_BY_CODE[execution.action.code]
    incident, container = execution.incident, execution.container
    problems = service.check_preconditions(db, incident, spec, container, gateway, execution.id)
    if problems:
        _log(execution, clock, "préconditions non remplies, rien n'a été exécuté")
        service.cancel(db, execution, " ; ".join(problems))
        return execution
    try:
        change_status(db, incident, lifecycle.REMEDIATING, None, f"{spec.name} : {container.name}", manual=False)
    except ConflictException as exc:
        service.cancel(db, execution, exc.message)
        return execution

    error = _perform(db, execution, spec, gateway, actuator, clock)
    if error:
        if execution.attempts == 0:
            service.cancel(db, execution, error)
            return execution
        return _fail(db, execution, S.EXECUTION_FAILED, f"Échec de l'action : {error}", clock)

    execution.status = S.ACTION_EXECUTED
    execution.executed_at = clock.now()
    _log(execution, clock, f"{spec.name} ({container.name}) : exécutée")
    audit.record(
        db, "remediation.executed", None, "remediation", execution.id,
        action=spec.code, container=container.name, attempts=execution.attempts,
    )
    db.commit()

    state = None
    try:
        state = gateway.inspect_container(container.docker_id).state
    except Exception as exc:  # noqa: BLE001
        _log(execution, clock, f"état du conteneur illisible : {exc}")
    if state != spec.expected_state:
        reason = f"Le conteneur est « {state} » au lieu de « {spec.expected_state} »"
        return _fail(db, execution, S.RECOVERY_FAILED, reason, clock)
    execution.status = S.TECHNICAL_SUCCESS
    _log(execution, clock, f"conteneur « {state} », comme attendu")
    db.commit()

    if spec.code == catalog.STOP:
        # Un arrêt protège la machine mais ne rétablit pas le service : la suite revient à un humain.
        execution.finished_at = clock.now()
        audit.record(db, "remediation.stopped_container", None, "remediation", execution.id)
        service.back_to_investigation(db, incident, "Conteneur arrêté : service coupé jusqu'à une action humaine")
        return execution

    db.expire_all()
    if stops.pending(db, incident):
        # La sonde globale peut rester en échec tant que les autres dépendances sont arrêtées.
        execution.finished_at = clock.now()
        message = f"{container.name} démarré. Un autre arrêt attend une décision."
        _log(execution, clock, message)
        service.back_to_investigation(db, incident, message)
        return execution

    change_status(db, incident, lifecycle.VERIFYING_RECOVERY, None, "Vérification du rétablissement", manual=False)
    started = clock.now()
    timeout = read_preferences(db).remediation_verify_seconds
    _log(execution, clock, f"Délai de vérification : {timeout} s")
    checker = RecoveryCheck(db, execution, gateway, http, clock)
    recovered, checks = verify_recovery(checker, clock, timeout)
    now = clock.now()
    if recovered:
        db.flush()  # conserver le journal avant de relire les alertes arrivées pendant les contrôles
        db.expire_all()
        message = _manual_review(execution, gateway, checks[-1])
        if message:
            execution.finished_at = now
            _log(execution, clock, message)
            service.back_to_investigation(db, incident, message)
            return execution
    db.add(
        RecoveryVerification(
            execution_id=execution.id, started_at=started, finished_at=now, recovered=recovered, checks=checks
        )
    )
    if not recovered:
        failing = [name for name, point in checks[-1].items() if isinstance(point, dict) and point.get("ok") is False]
        reason = "Service non rétabli après vérification"
        return _fail(db, execution, S.RECOVERY_FAILED, reason + (f" ({', '.join(failing)})" if failing else ""), clock)

    execution.status = S.SERVICE_RECOVERED
    execution.recovered_at = now
    execution.finished_at = now
    delay = (now - _utc(incident.detected_at)).total_seconds()
    _log(execution, clock, f"service rétabli, {delay:.0f} s après la détection")
    audit.record(
        db, "remediation.service_recovered", None, "remediation", execution.id, seconds_since_detection=round(delay, 1)
    )
    if any(a.detector == "zscore" and a.code in zscore.METRICS and (a.evidence or {}).get("docker_id")
           for a in incident.alerts):
        # Le contrôle de la cible ne couvre pas forcément les anomalies des autres conteneurs.
        message = "Service rétabli. Les mesures de l’incident doivent rester normales pendant 60 secondes."
        execution.logs = [*execution.logs, {"kind": "monitor_metrics", "at": now.isoformat(), "message": message}]
        service.back_to_investigation(db, incident, message)
    else:
        change_status(db, incident, lifecycle.RESOLVED, None, f"Service rétabli par RecoverAI ({spec.name})", manual=False)
    return execution
