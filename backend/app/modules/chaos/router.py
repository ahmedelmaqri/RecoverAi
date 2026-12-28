"""API du Chaos Lab : lecture pour l'Admin et l'Operator, lancement réservé à l'Admin (cahier §4.1, §8).

Le lancement ne fait qu'enregistrer l'exécution et la confier au worker de
chaos : aucune panne n'est jouée dans la requête HTTP (cahier §9).
"""
from typing import Annotated, Callable, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import ResourceNotFoundException
from app.core.pagination import Page, PaginationParams
from app.core.permissions import require_admin, require_operator_or_admin
from app.database import get_db
from app.database.models import ChaosRun, ChaosScenario, User
from app.modules.audit import service as audit
from app.modules.chaos import service
from app.modules.chaos.schemas import RunCreate, RunResponse, ScenarioResponse

router = APIRouter(prefix="/chaos", tags=["Chaos Lab"])

DbSession = Annotated[Session, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_admin)]
MemberUser = Annotated[User, Depends(require_operator_or_admin)]


def dispatch_to_chaos_worker(run_id: int) -> None:
    from app.workers.celery_app import celery_app

    celery_app.send_task("recoverai.chaos_run", args=[run_id], queue="chaos")


def get_run_dispatcher() -> Callable[[int], None]:
    """Dépendance remplacée dans les tests (aucun broker nécessaire)."""
    return dispatch_to_chaos_worker


def run_response(run: ChaosRun) -> RunResponse:
    return RunResponse(
        id=run.id,
        scenario_code=run.scenario.code,
        label=run.label,
        container_id=run.container_id,
        container_name=run.container.name,
        campaign=run.campaign,
        status=run.status,
        seed=run.seed,
        duration_seconds=run.duration_seconds,
        parameters=run.parameters or {},
        created_at=run.created_at,
        fault_started_at=run.fault_started_at,
        fault_ended_at=run.fault_ended_at,
        recovered_at=run.recovered_at,
        error=run.error,
    )


@router.get("/scenarios", response_model=list[ScenarioResponse], summary="Catalogue des scénarios de panne")
def list_scenarios(_: MemberUser, db: DbSession) -> list[ScenarioResponse]:
    scenarios = db.execute(select(ChaosScenario).order_by(ChaosScenario.id)).scalars()
    return [ScenarioResponse.model_validate(s, from_attributes=True) for s in scenarios]


@router.post(
    "/runs",
    response_model=RunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lancer un scénario de panne sur le laboratoire",
)
def create_run(
    payload: RunCreate,
    admin: AdminUser,
    db: DbSession,
    dispatch: Annotated[Callable[[int], None], Depends(get_run_dispatcher)],
) -> RunResponse:
    run = service.create_run(
        db, payload.scenario_code, container_id=payload.container_id, seed=payload.seed, requested_by=admin
    )
    audit.record(db, "chaos.run_requested", admin, "chaos_run", run.id, scenario=payload.scenario_code)
    db.commit()
    dispatch(run.id)
    return run_response(run)


@router.get("/runs", response_model=Page[RunResponse], summary="Historique des pannes injectées")
def list_runs(
    _: MemberUser,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends()],
    label: Optional[str] = Query(None, description="Filtrer par classe de cause"),
    campaign: Optional[str] = Query(None, description="Filtrer par campagne"),
) -> Page[RunResponse]:
    stmt = select(ChaosRun)
    if label:
        stmt = stmt.where(ChaosRun.label == label)
    if campaign:
        stmt = stmt.where(ChaosRun.campaign == campaign)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    runs = db.execute(
        stmt.options(selectinload(ChaosRun.scenario), selectinload(ChaosRun.container))
        .order_by(ChaosRun.id.desc())
        .limit(pagination.limit)
        .offset(pagination.offset)
    ).scalars()
    return Page(items=[run_response(r) for r in runs], total=total, limit=pagination.limit, offset=pagination.offset)


@router.get("/runs/{run_id}", response_model=RunResponse, summary="Détail d'une panne injectée")
def get_run(run_id: int, _: MemberUser, db: DbSession) -> RunResponse:
    run = db.get(ChaosRun, run_id)
    if run is None:
        raise ResourceNotFoundException("Exécution introuvable.")
    return run_response(run)
