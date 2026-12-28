from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.permissions import require_admin, require_operator_or_admin
from app.database import get_db
from app.database.models import Environment, User
from app.modules.audit import service as audit
from app.modules.environments import service
from app.modules.environments.schemas import EnvironmentResponse, EnvironmentUpdate, LinkedApplication

router = APIRouter(prefix="/environments", tags=["Environments"])

DbSession = Annotated[Session, Depends(get_db)]


def _to_response(environment: Environment) -> EnvironmentResponse:
    return EnvironmentResponse(
        id=environment.id,
        name=environment.name,
        description=environment.description,
        is_production=environment.is_production,
        auto_remediate_low_risk=environment.auto_remediate_low_risk,
        policy=service.policy_for(environment),
        applications=[
            LinkedApplication(id=app.id, name=app.name, status=app.status)
            for app in sorted(environment.applications, key=lambda a: a.name)
        ],
        created_at=environment.created_at,
        updated_at=environment.updated_at,
    )


@router.get("", response_model=list[EnvironmentResponse], summary="Lister les environnements")
def list_environments(
    _: Annotated[User, Depends(require_operator_or_admin)],
    db: DbSession,
) -> list[EnvironmentResponse]:
    # Trois environnements fixes (seeds) : pas de pagination nécessaire.
    return [_to_response(e) for e in service.list_environments(db)]


@router.get("/{environment_id}", response_model=EnvironmentResponse, summary="Consulter un environnement")
def get_environment(
    environment_id: int,
    _: Annotated[User, Depends(require_operator_or_admin)],
    db: DbSession,
) -> EnvironmentResponse:
    return _to_response(service.get_environment(db, environment_id))


@router.patch("/{environment_id}", response_model=EnvironmentResponse, summary="Modifier un environnement")
def update_environment(
    environment_id: int,
    payload: EnvironmentUpdate,
    admin: Annotated[User, Depends(require_admin)],
    db: DbSession,
) -> EnvironmentResponse:
    environment = service.get_environment(db, environment_id)
    environment = service.update_environment(db, environment, payload)
    audit.record(
        db, "environment.updated", admin, "environment", environment.id,
        environment=environment.name, **payload.model_dump(exclude_unset=True)
    )
    db.commit()
    return _to_response(environment)
