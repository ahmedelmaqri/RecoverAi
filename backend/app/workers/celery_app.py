"""Application Celery de RecoverAI (broker et backend : Redis).

Lancement (voir docker-compose.yml) :
  celery -A app.workers.celery_app worker --loglevel=INFO
  celery -A app.workers.celery_app beat --loglevel=INFO
"""
import logging

from celery import Celery
from celery.schedules import schedule, schedstate
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.database import SessionLocal
from app.modules.settings.service import read_preferences

settings = get_settings()


class CollectionSchedule(schedule):
    """Beat relit la cadence sans redémarrage et garde la date de la dernière collecte."""

    def is_due(self, last_run_at):
        try:
            with SessionLocal() as db:
                interval = read_preferences(db).collection_interval_seconds
        except SQLAlchemyError:
            logging.getLogger(__name__).warning("Cadence indisponible, nouvelle tentative dans 5 s.")
            return schedstate(False, 5.0)
        due, delay = schedule(interval, nowfun=self.now).is_due(last_run_at)
        return schedstate(due, min(delay, 5.0))


celery_app = Celery("recoverai", broker=settings.redis_url, backend=settings.redis_url)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=3600,
    # Une collecte en retard est inutile : on ne la garde pas plus d'un intervalle.
    task_default_expires=settings.collection_interval_seconds,
    worker_prefetch_multiplier=1,
    # Les pannes passent par une file dédiée, consommée par le seul worker de chaos (lot 4.1).
    # Les remédiations aussi (lot 6) : le worker de collecte ne peut modifier aucun conteneur.
    task_routes={
        "recoverai.chaos_*": {"queue": "chaos"},
        "recoverai.remediation_*": {"queue": "remediation"},
    },
    beat_schedule={
        "collect-metrics": {
            "task": "recoverai.collect_metrics",
            "schedule": CollectionSchedule(settings.collection_interval_seconds),
            "options": {"expires": 5},
        },
        "discover-containers": {
            "task": "recoverai.discover_containers",
            "schedule": float(settings.discovery_interval_seconds),
        },
        "purge-old-metrics": {
            "task": "recoverai.purge_old_metrics",
            "schedule": 24 * 3600.0,
        },
    },
)

celery_app.autodiscover_tasks(["app.workers"], related_name="tasks", force=True)
