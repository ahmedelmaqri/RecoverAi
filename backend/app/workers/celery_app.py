"""Application Celery de RecoverAI (broker et backend : Redis).

Lancement (voir docker-compose.yml) :
  celery -A app.workers.celery_app worker --loglevel=INFO
  celery -A app.workers.celery_app beat --loglevel=INFO
"""
from celery import Celery

from app.core.config import get_settings

settings = get_settings()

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
            "schedule": float(settings.collection_interval_seconds),
            "options": {"expires": settings.collection_interval_seconds},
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
