"""Routage principal de l'API REST version 1."""
from fastapi import APIRouter

from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.chaos.router import router as chaos_router
from app.modules.incidents.notifications import router as notifications_router
from app.modules.incidents.router import router as incidents_router
from app.modules.discovery.router import infrastructure_router
from app.modules.discovery.router import router as discovery_router
from app.modules.environments.router import router as environments_router
from app.modules.ml.router import router as ml_router
from app.modules.monitoring.router import router as monitoring_router
from app.modules.remediation.router import router as remediation_router
from app.modules.results.router import router as results_router
from app.modules.settings.router import router as settings_router
from app.modules.users.router import router as users_router

api_v1_router = APIRouter(prefix="/api/v1")

# Enregistrement des sous-routeurs de modules
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(environments_router)
api_v1_router.include_router(settings_router)
api_v1_router.include_router(discovery_router)
api_v1_router.include_router(infrastructure_router)
api_v1_router.include_router(monitoring_router)
api_v1_router.include_router(chaos_router)
api_v1_router.include_router(incidents_router)
api_v1_router.include_router(notifications_router)
api_v1_router.include_router(remediation_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(results_router)
api_v1_router.include_router(ml_router)

__all__ = ["api_v1_router"]
