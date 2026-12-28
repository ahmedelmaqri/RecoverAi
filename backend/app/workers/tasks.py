"""Tâches périodiques : collecte + détection + diagnostic (15 s), découverte (5 min), purge de rétention (24 h)."""
import logging
from dataclasses import asdict

from app.database import SessionLocal
from app.integrations.docker import SdkDockerGateway
from app.modules.detection.service import detect_once
from app.modules.discovery.service import run_scan
from app.modules.monitoring.collector import collect_once, purge_old_metrics
from app.workers.celery_app import celery_app

logger = logging.getLogger("recoverai.workers")


def _diagnose(db, gateway) -> int:
    """Diagnostic puis proposition de remédiation. Un échec ici n'arrête jamais la collecte."""
    from app.modules.diagnosis.service import diagnose_pending
    from app.modules.remediation.recovery import reconcile
    from app.modules.remediation.router import dispatch_to_remediation_worker
    from app.modules.remediation.service import expire_stale, propose_from_diagnosis, resume_starts

    def propose(session, incident, diagnosis):
        return propose_from_diagnosis(session, incident, diagnosis, gateway, dispatch_to_remediation_worker)

    try:
        reconcile(db, gateway)
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("Impossible de vérifier les reprises de service.")
    try:
        expire_stale(db)
        count = diagnose_pending(db, propose, gateway)
        resume_starts(db, gateway, dispatch_to_remediation_worker)
        return count
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("Diagnostic impossible pour cette collecte.")
        return 0


@celery_app.task(name="recoverai.collect_metrics", ignore_result=True)
def collect_metrics() -> dict:
    gateway = SdkDockerGateway()
    try:
        with SessionLocal() as db:
            summary = asdict(collect_once(db, gateway))
            # Détection juste après la collecte (cahier §5.5) : règles + z-score → alertes → incidents.
            summary["detection"] = asdict(detect_once(db))
            summary["diagnosed"] = _diagnose(db, gateway)
            return summary
    finally:
        gateway.close()


@celery_app.task(name="recoverai.discover_containers", ignore_result=True)
def discover_containers() -> dict:
    gateway = SdkDockerGateway()
    try:
        with SessionLocal() as db:
            return run_scan(db, gateway).model_dump()
    finally:
        gateway.close()


@celery_app.task(name="recoverai.purge_old_metrics", ignore_result=True)
def purge_metrics() -> int:
    with SessionLocal() as db:
        return purge_old_metrics(db)


# --- Chaos Lab (file « chaos », worker dédié) ------------------------------------


@celery_app.task(name="recoverai.chaos_run", ignore_result=True, expires=None, soft_time_limit=900, time_limit=960)
def chaos_run(run_id: int) -> str:
    from app.integrations.docker.chaos import SdkChaosActuator
    from app.modules.chaos.lab_client import HttpLabFaultClient
    from app.modules.chaos.service import execute_run

    actuator, lab = SdkChaosActuator(), HttpLabFaultClient()
    try:
        with SessionLocal() as db:
            return execute_run(db, run_id, actuator, lab).status
    finally:
        actuator.close()
        lab.close()


# --- Remédiation (file « remediation », worker dédié) ------------------------------


# Jusqu'à 600 s de vérification, en plus des tentatives Docker et contrôles HTTP.
@celery_app.task(name="recoverai.remediation_execute", ignore_result=True, soft_time_limit=720, time_limit=750)
def remediation_execute(execution_id: int) -> str:
    import httpx

    from app.core.config import get_settings
    from app.integrations.docker.remediation import SdkRemediationActuator
    from app.modules.remediation.executor import execute

    gateway = SdkDockerGateway()
    try:
        with SessionLocal() as db, httpx.Client(timeout=get_settings().health_check_timeout_seconds) as http:
            return execute(db, execution_id, gateway, SdkRemediationActuator(), http).status
    finally:
        gateway.close()
