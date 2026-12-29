"""lab-api — petite API métier servant de cible au Chaos Lab (cahier des charges §5.12).

- `/items` : trafic « normal » généré par lab-load, dépend de lab-db.
- `/health` : 200 si l'API et lab-db répondent, 503 sinon (dépendance visible).
- `/faults/*` : injection de pannes CPU, mémoire et erreurs 500, protégée par
  l'en-tête `X-Lab-Token`. Désactivée si LAB_FAULT_TOKEN est vide.

Les arrêts de conteneur (crash, lab-db arrêtée) ne passent pas par cette API :
ils seront pilotés via Docker par le module Chaos de RecoverAI (lot 4.1).
"""
import hmac
import logging
import os
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.db import Database, DatabaseUnavailable, database_from_env
from app.faults import MAX_DURATION_SECONDS, FaultManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("lab-api")

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        if get_database.cache_info().currsize:
            get_database().close()
            get_database.cache_clear()


app = FastAPI(title="RecoverAI lab-api", version="1.0.0", lifespan=lifespan)


@lru_cache
def get_database() -> Database:
    return database_from_env()


@lru_cache
def get_fault_manager() -> FaultManager:
    return FaultManager()


def get_fault_token() -> str:
    return os.environ.get("LAB_FAULT_TOKEN", "")


DbDep = Annotated[Database, Depends(get_database)]
FaultsDep = Annotated[FaultManager, Depends(get_fault_manager)]


def require_lab_token(
    token: Annotated[str, Depends(get_fault_token)],
    x_lab_token: Annotated[Optional[str], Header()] = None,
) -> None:
    if not token:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Injection de pannes désactivée (LAB_FAULT_TOKEN vide).")
    if x_lab_token is None or not hmac.compare_digest(x_lab_token, token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton de lab invalide.")


# --- Endpoints métier ---------------------------------------------------------

class ItemCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


def _check_simulated_failure(faults: FaultManager) -> None:
    if faults.should_fail():
        logger.error("Exception: échec simulé (panne APP_ERROR_5XX active).")
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Erreur interne simulée.")


def _database_error(exc: DatabaseUnavailable) -> HTTPException:
    logger.error("ERROR base de données injoignable : %s", exc)
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Base de données indisponible.")


@app.get("/items")
def list_items(db: DbDep, faults: FaultsDep, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> list[dict]:
    _check_simulated_failure(faults)
    try:
        return db.list_items(limit)
    except DatabaseUnavailable as exc:
        raise _database_error(exc)


@app.post("/items", status_code=status.HTTP_201_CREATED)
def create_item(payload: ItemCreate, db: DbDep, faults: FaultsDep) -> dict:
    _check_simulated_failure(faults)
    try:
        return db.add_item(payload.name)
    except DatabaseUnavailable as exc:
        raise _database_error(exc)


@app.get("/health")
def health(db: DbDep) -> dict:
    try:
        db.ping()
    except DatabaseUnavailable as exc:
        logger.error("ERROR health check : dépendance lab-db injoignable : %s", exc)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "degraded", "dependencies": {"lab-db": "down"}},
        )
    return {"status": "ok", "dependencies": {"lab-db": "up"}}


# --- Injection de pannes --------------------------------------------------------

Duration = Field(..., gt=0, le=MAX_DURATION_SECONDS, description="Durée maximale de la panne (s)")


class CpuFault(BaseModel):
    workers: int = Field(1, ge=1, le=4)
    duration_seconds: float = Duration


class MemoryFault(BaseModel):
    mb_per_step: int = Field(16, ge=1, le=64)
    step_seconds: float = Field(1.0, ge=0.1, le=60)
    duration_seconds: float = Duration


class ErrorFault(BaseModel):
    error_rate: float = Field(..., gt=0, le=1)
    duration_seconds: float = Duration


faults_router_dependencies = [Depends(require_lab_token)]


@app.get("/faults", dependencies=faults_router_dependencies)
def list_faults(faults: FaultsDep) -> dict:
    return {"active": faults.active(), "leaked_mb": faults.leaked_megabytes()}


@app.post("/faults/cpu", status_code=status.HTTP_202_ACCEPTED, dependencies=faults_router_dependencies)
def fault_cpu(payload: CpuFault, faults: FaultsDep) -> dict:
    faults.start_cpu(payload.workers, payload.duration_seconds)
    return {"started": "cpu", **payload.model_dump()}


@app.post("/faults/memory", status_code=status.HTTP_202_ACCEPTED, dependencies=faults_router_dependencies)
def fault_memory(payload: MemoryFault, faults: FaultsDep) -> dict:
    faults.start_memory(payload.mb_per_step, payload.step_seconds, payload.duration_seconds)
    return {"started": "memory", **payload.model_dump()}


@app.post("/faults/errors", status_code=status.HTTP_202_ACCEPTED, dependencies=faults_router_dependencies)
def fault_errors(payload: ErrorFault, faults: FaultsDep) -> dict:
    faults.start_errors(payload.error_rate, payload.duration_seconds)
    return {"started": "errors", **payload.model_dump()}


@app.post("/faults/crash", status_code=status.HTTP_202_ACCEPTED, dependencies=faults_router_dependencies)
def fault_crash(faults: FaultsDep) -> dict:
    faults.crash()
    return {"started": "crash"}


@app.post("/faults/reset", dependencies=faults_router_dependencies)
def fault_reset(faults: FaultsDep) -> dict:
    faults.reset()
    return {"active": []}
