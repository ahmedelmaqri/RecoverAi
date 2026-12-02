"""Tâches périodiques : collecte (15 s), découverte (5 min), purge de rétention (24 h)."""
import logging
from dataclasses import asdict

from app.database import SessionLocal
from app.integrations.docker import SdkDockerGateway
from app.modules.discovery.service import run_scan
from app.modules.monitoring.collector import collect_once, purge_old_metrics
from app.workers.celery_app import celery_app

logger = logging.getLogger("recoverai.workers")


@celery_app.task(name="recoverai.collect_metrics", ignore_result=True)
def collect_metrics() -> dict:
    gateway = SdkDockerGateway()
    try:
        with SessionLocal() as db:
            return asdict(collect_once(db, gateway))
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
