"""Vérification du retour du service et des performances à partir des collectes."""
from datetime import datetime, timedelta, timezone
from math import isfinite

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Alert, ApplicationStatus, HealthCheckResult, Incident, MetricSample, RemediationExecution
from app.integrations.docker import ContainerNotFoundError, DockerGateway, DockerUnavailableError
from app.modules.audit import service as audit
from app.modules.detection import zscore
from app.modules.incidents import lifecycle as L
from app.modules.incidents.service import change_status
from app.modules.ml.features import Z_CLIP, z_from_stats
from app.modules.monitoring.endpoints import HEALTHCHECK_URL_LABEL, api_container
from app.modules.remediation import catalog, service, stops
from app.modules.remediation import statuses as S
from app.modules.settings.service import read_preferences

STABILITY = timedelta(seconds=60)
HTTP_FAILURES = {"ENDPOINT_UNREACHABLE", "HTTP_ERROR", "DEPENDENCY_DOWN"}
OUTAGES = HTTP_FAILURES | set(stops.EXIT_CODES) | {"CONTAINER_UNHEALTHY", "OOM_KILLED", "CONTAINER_RESTARTED"}
CANDIDATES = (L.DETECTED, L.INVESTIGATING)


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _cancel_obsolete(db: Session, gateway: DockerGateway) -> None:
    for execution_id in service._active_ids(db, RemediationExecution.status == S.ACTION_REQUESTED):
        execution = service.get_execution(db, execution_id)
        target = execution.container
        docker_id = target.docker_id
        repeated = execution.origin == S.ORIGIN_POLICY and stops.repeated(execution.incident, target)
        if repeated:
            reason = "Panne répétitive détectée. Intervention manuelle nécessaire."
        elif execution.action.code == catalog.START and target.is_monitored:
            try:
                live = gateway.inspect_container(docker_id)
            except (ContainerNotFoundError, DockerUnavailableError):
                continue
            if live.state != "running" or live.docker_id != docker_id:
                continue
            reason = f"Docker signale que {target.name} est déjà en marche. Démarrage inutile."
        else:
            continue

        # Ne pas annuler une décision prise pendant la lecture de Docker.
        execution = service._lock(db, execution_id)
        if (execution.status == S.ACTION_REQUESTED and execution.started_at is None
                and execution.approval and execution.approval.status == service.PENDING
                and execution.container.docker_id == docker_id):
            if not repeated:
                execution.logs = [*(execution.logs or []), {
                    "kind": "external_start", "at": datetime.now(timezone.utc).isoformat(),
                    "message": "Vérification de la stabilité du service sans intervention de RecoverAI.",
                }]
            service.cancel(db, execution, reason)
        else:
            db.rollback()


def _normal(alert: Alert, sample: MetricSample, check: HealthCheckResult | None) -> bool:
    """Comparer à la même référence qu'à l'alerte, même si la baseline a dérivé."""
    evidence = alert.evidence or {}
    if alert.code == "cpu_percent" and alert.detector == "rule":
        cpu = sample.cpu_percent
        return cpu is not None and isfinite(cpu) and 0 <= cpu <= evidence.get("cpu_limit", -1)
    median, mad, k = evidence.get("baseline_median"), evidence.get("baseline_mad"), evidence.get("k")
    if alert.code not in zscore.METRICS or median is None or not k:
        return False
    if alert.code == "latency_ms":
        value = check.latency_ms if check else None
    else:
        value = getattr(sample, alert.code)
    if value is None or not isfinite(value):
        return False
    if mad is not None:
        return mad > 0 and abs(z_from_stats(value, median, mad)) <= k
    # Une ancienne anomalie peut faire partie d'un incident mixte. Un score
    # plafonné ne permet pas de reconstituer la dispersion de la référence.
    if not alert.zscore or abs(alert.zscore) >= Z_CLIP or alert.observed_value is None:
        return False
    tolerance = abs((alert.observed_value - median) / alert.zscore) * k
    return abs(value - median) <= tolerance


def _stable(db: Session, incident: Incident, now: datetime, max_gap: timedelta,
            after: datetime | None = None, failed: RemediationExecution | None = None) -> bool:
    app = incident.application
    if app.status != ApplicationStatus.VALIDATED:
        return False
    targets = {a.container_id: a.container for a in incident.alerts}
    if failed:
        targets[failed.container_id] = failed.container
        if any(not (a.evidence or {}).get("docker_id") for a in incident.alerts):
            return False
    anomalies = [a for a in incident.alerts if a.code in zscore.METRICS]
    performance_only = len(anomalies) == len(incident.alerts)
    api = api_container(app.containers)
    if api and api.is_monitored:
        targets[api.id] = api
    if any(c.maintenance or not c.is_monitored or c.application_id != app.id or c.state != "running" for c in targets.values()):
        return False
    for a in incident.alerts:
        identity = (a.evidence or {}).get("docker_id")
        if identity and identity != a.container.docker_id:
            return False

    # Une collecte utilise le même horodatage pour toutes les cibles de l'application.
    since = max(_utc(incident.last_alert_at), now - STABILITY - 2 * max_gap)
    for target in targets.values():
        if target.instance_since:
            since = max(since, _utc(target.instance_since))
        if target.monitoring_resumed_at:
            since = max(since, _utc(target.monitoring_resumed_at))
    if after is not None:
        since = max(since, _utc(after))
    samples = db.scalars(select(MetricSample).where(
        MetricSample.container_id.in_(targets), MetricSample.collected_at >= since,
        MetricSample.collected_at <= now,
    ).order_by(MetricSample.collected_at.desc()))
    frames: dict[datetime, dict[int, MetricSample]] = {}
    for sample in samples:
        at = _utc(sample.collected_at)
        frames.setdefault(at, {})[sample.container_id] = sample
    if not frames:
        return False
    latest = next(iter(frames))
    checks = {(h.container_id, _utc(h.checked_at)): h for h in db.scalars(select(HealthCheckResult).where(
        HealthCheckResult.container_id.in_(targets), HealthCheckResult.checked_at >= since,
        HealthCheckResult.checked_at <= now,
    ))}
    http_required = {c.id for c in targets.values() if (c.labels or {}).get(HEALTHCHECK_URL_LABEL)}
    if failed:
        service_id = api.id if api and api.is_monitored else failed.container_id
        if failed.verification and failed.verification.checks:
            last = failed.verification.checks[-1]
            if last.get("http", {}).get("ok") is False:
                http_required.add(service_id)
    http_required.update(a.container_id for a in incident.alerts if a.code in HTTP_FAILURES)
    http_required.update(cid for cid, _ in checks)
    native_required = {a.container_id for a in incident.alerts if a.code == "CONTAINER_UNHEALTHY"}
    native_required.update(cid for frame in frames.values() for cid, s in frame.items() if s.health is not None)
    dependencies = {cid: set() for cid in targets}
    for a in incident.alerts:
        dependencies[a.container_id].update((a.evidence or {}).get("dependencies") or {})
    for (cid, _), check in checks.items():
        dependencies[cid].update(check.dependencies or {})
    # Une sonde qui disparaît à la panne ne doit pas rendre le contrôle moins strict.
    for cid in targets:
        prior = db.scalar(select(HealthCheckResult).where(
            HealthCheckResult.container_id == cid, HealthCheckResult.checked_at < incident.detected_at,
            HealthCheckResult.checked_at >= incident.detected_at - 2 * max_gap,
        ).order_by(HealthCheckResult.checked_at.desc()).limit(1))
        if prior:
            http_required.add(cid)
            dependencies[cid].update(prior.dependencies or {})

    previous = now
    for at, frame in frames.items():
        if previous - at > max_gap or frame.keys() != targets.keys():
            return False
        previous = at
        verified = False
        for cid, sample in frame.items():
            if (sample.status != "ok" or sample.state != "running" or sample.health not in (None, "healthy")
                    or sample.oom_killed or sample.restart_count != frames[latest][cid].restart_count):
                return False
            if failed and sample.log_error_count != 0:
                return False
            if cid in native_required and sample.health != "healthy":
                return False
            check = checks.get((cid, at))
            if cid in http_required:
                if not check or not check.success:
                    return False
                deps = check.dependencies or {}
                if not dependencies[cid].issubset(deps) or any(str(v).lower() != "up" for v in deps.values()):
                    return False
            verified |= sample.health == "healthy" or check is not None
        # Les mesures Docker suffisent pour une anomalie de performance isolée.
        # Une panne de disponibilité exige toujours une sonde de santé.
        if not verified and (failed or not performance_only):
            return False
        for a in anomalies:
            if not _normal(a, frame[a.container_id], checks.get((a.container_id, at))):
                return False
        if latest - at >= STABILITY:
            return True
    return False


def _last_action(db: Session, incident: Incident) -> RemediationExecution | None:
    return db.scalar(select(RemediationExecution).where(
        RemediationExecution.incident_id == incident.id,
        (RemediationExecution.started_at.is_not(None)) | (RemediationExecution.finished_at.is_(None)),
    ).order_by(RemediationExecution.id.desc()).limit(1).execution_options(populate_existing=True))


def reconcile(db: Session, gateway: DockerGateway, now: datetime | None = None) -> None:
    """Annuler dès le retour Docker. Résoudre uniquement après une minute de contrôles fiables."""
    now = now or datetime.now(timezone.utc)
    db.expire_all()
    _cancel_obsolete(db, gateway)
    interval = read_preferences(db).collection_interval_seconds
    max_gap = timedelta(seconds=interval * 1.5 + 2)
    # L'identité relevée à la détection exclut les anciens incidents sans preuve de la cible.
    candidates = select(Incident).join(Incident.alerts).where(
        Incident.status.in_(CANDIDATES), Incident.last_alert_at <= now - STABILITY,
        Alert.code.in_(OUTAGES.union(zscore.METRICS)), Alert.evidence["docker_id"].as_string().is_not(None),
    )
    for incident in db.scalars(candidates).unique().all():
        action = _last_action(db, incident)
        failed = action if action and action.status == S.RECOVERY_FAILED else None
        after = None
        if action:
            if not action.finished_at:
                continue
            if failed:
                # Seule une minute entière après la fin de la tentative fait foi.
                after = action.finished_at
            elif action.status == S.SERVICE_RECOVERED and any(
                log.get("kind") == "monitor_metrics" for log in action.logs
            ):
                after = action.executed_at
            else:
                continue
        if not _stable(db, incident, now, max_gap, after, failed):
            continue
        # Même ordre de verrouillage que la création d'une demande.
        last_alert = incident.last_alert_at
        db.refresh(incident.application, with_for_update=True)
        db.refresh(incident, with_for_update=True)
        manual = any(e.user_id is not None and e.from_status != L.MAINTENANCE
                     and e.to_status in (L.INVESTIGATING, L.REOPENED)
                     for e in incident.events)
        if (manual or incident.status not in CANDIDATES or incident.last_alert_at != last_alert
                or _last_action(db, incident) is not action):
            db.rollback()
            continue
        metrics = sorted({a.code for a in incident.alerts if a.code in zscore.METRICS})
        event = "incident.performance_recovered" if action else "incident.recovered_externally"
        message = "Résolution automatique après 60 secondes de stabilité."
        details = {}
        if failed:
            event = "incident.recovered_after_failure"
            details = {"execution_id": failed.id, "incident_id": incident.id}
            message += f" Retour du service constaté après l’échec de la tentative n° {failed.id}, conservée en échec."
        audit.record(db, event, None, "incident", incident.id,
                     stable_seconds=int(STABILITY.total_seconds()), metrics=metrics, **details)
        if metrics:
            labels = ", ".join(zscore.LABELS[code] for code in metrics)
            message += f" Retour à la normale confirmé pour les mesures suivantes ({labels})."
        if not action:
            message += " Aucune réparation exécutée par RecoverAI."
        change_status(db, incident, L.RESOLVED, None, message, manual=False)
