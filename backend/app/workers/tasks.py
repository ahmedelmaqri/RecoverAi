"""Tâches périodiques : collecte + détection (15 s), découverte (5 min), purge de rétention (24 h)."""
import logging
from dataclasses import asdict

from app.database import SessionLocal
from app.integrations.docker import SdkDockerGateway
from app.modules.detection.service import detect_once
from app.modules.discovery.service import run_scan
from app.modules.monitoring.collector import collect_once, purge_old_metrics
from app.workers.celery_app import celery_app

logger = logging.getLogger("recoverai.workers")


@celery_app.task(name="recoverai.collect_metrics", ignore_result=True)
def collect_metrics() -> dict:
    gateway = SdkDockerGateway()
    try:
        with SessionLocal() as db:
            summary = asdict(collect_once(db, gateway))
            # Détection juste après la collecte (cahier §5.5) : règles + z-score → alertes → incidents.
            summary["detection"] = asdict(detect_once(db))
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
