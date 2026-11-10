"""Routage principal de l'API REST version 1."""
from fastapi import APIRouter

from app.modules.auth.router import router as auth_router

api_v1_router = APIRouter(prefix="/api/v1")

# Enregistrement des sous-routeurs de modules
api_v1_router.include_router(auth_router)

__all__ = ["api_v1_router"]
