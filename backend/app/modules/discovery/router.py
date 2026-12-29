from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.pagination import Page, PaginationParams
from app.core.permissions import require_admin, require_operator_or_admin
from app.database import get_db
from app.database.models import Application, ApplicationStatus, Container, User
from app.integrations.docker import DockerGateway, DockerUnavailableError, get_docker_gateway
from app.modules.audit import service as audit
from app.modules.discovery import service
from app.modules.discovery.schemas import (
    ApplicationDetailResponse,
    ApplicationResponse,
    ContainerResponse,
    ContainerUpdate,
    EnvironmentRef,
    ScanSummary,
    ValidationRequest,
)

DbSession = Annotated[Session, Depends(get_db)]
AdminUser = Annotated[User, Depends(require_admin)]
MemberUser = Annotated[User, Depends(require_operator_or_admin)]

router = APIRouter(prefix="/discovery", tags=["Discovery"])
infrastructure_router = APIRouter(prefix="/infrastructure", tags=["Infrastructure"])


def _container_response(container: Container) -> ContainerResponse:
    return ContainerResponse.model_validate(container, from_attributes=True)


def _application_response(application: Application) -> ApplicationResponse:
    return ApplicationResponse(
        id=application.id,
        name=application.name,
        compose_project=application.compose_project,
        status=application.status,
        environment=EnvironmentRef(id=application.environment.id, name=application.environment.name),
        container_count=len(application.containers),
        created_at=application.created_at,
        updated_at=application.updated_at,
    )


def _application_detail(application: Application) -> ApplicationDetailResponse:
    return ApplicationDetailResponse(
        **_application_response(application).model_dump(),
        containers=[_container_response(c) for c in sorted(application.containers, key=lambda c: c.id)],
    )


@router.post("/scan", response_model=ScanSummary, summary="Scanner les conteneurs Docker")
def scan(
    _: AdminUser,
    db: DbSession,
    gateway: Annotated[DockerGateway, Depends(get_docker_gateway)],
) -> ScanSummary:
    try:
        return service.run_scan(db, gateway)
    except DockerUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


@router.get(
    "/pending",
    response_model=list[ApplicationDetailResponse],
    summary="Applications découvertes en attente de validation",
)
def pending(_: AdminUser, db: DbSession) -> list[ApplicationDetailResponse]:
    return [_application_detail(a) for a in service.list_pending(db)]


@router.post(
    "/{application_id}/validate",
    response_model=ApplicationDetailResponse,
    summary="Approuver ou rejeter une application découverte",
)
def validate(
    application_id: int, payload: ValidationRequest, admin: AdminUser, db: DbSession
) -> ApplicationDetailResponse:
    application = service.get_application(db, application_id)
    application = service.validate_application(db, application, payload)
    audit.record(db, "application.decided", admin, "application", application.id, **payload.model_dump())
    db.commit()
    return _application_detail(application)


@infrastructure_router.get(
    "/applications", response_model=Page[ApplicationResponse], summary="Lister les applications"
)
def list_applications(
    _: MemberUser,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends()],
    status_filter: Annotated[Optional[ApplicationStatus], Query(alias="status")] = None,
) -> Page[ApplicationResponse]:
    items, total = service.list_applications(db, pagination.limit, pagination.offset, status_filter)
    return Page[ApplicationResponse](
        items=[_application_response(a) for a in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@infrastructure_router.get(
    "/applications/{application_id}",
    response_model=ApplicationDetailResponse,
    summary="Consulter une application et ses conteneurs",
)
def get_application(application_id: int, _: MemberUser, db: DbSession) -> ApplicationDetailResponse:
    return _application_detail(service.get_application(db, application_id))


@infrastructure_router.get(
    "/containers", response_model=Page[ContainerResponse], summary="Lister les conteneurs"
)
def list_containers(
    _: MemberUser,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends()],
    application_id: Optional[int] = None,
) -> Page[ContainerResponse]:
    items, total = service.list_containers(db, pagination.limit, pagination.offset, application_id)
    return Page[ContainerResponse](
        items=[_container_response(c) for c in items],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@infrastructure_router.patch(
    "/containers/{container_id}",
    response_model=ContainerResponse,
    summary="Modifier les autorisations d'un conteneur",
)
def update_container(
    container_id: int, payload: ContainerUpdate, admin: AdminUser, db: DbSession
) -> ContainerResponse:
    container = service.get_container(db, container_id)
    container = service.update_container(db, container, payload, admin)
    audit.record(
        db, "container.permissions_changed", admin, "container", container.id,
        name=container.name,
        is_monitored=container.is_monitored,
        is_remediation_allowed=container.is_remediation_allowed,
        is_chaos_target=container.is_chaos_target,
    )
    db.commit()
    return _container_response(container)
