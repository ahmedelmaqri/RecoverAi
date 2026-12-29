"""Découverte Docker et autorisations (cahier des charges §4.3 et §5.3).

Workflow : scan → regroupement par projet Compose → nouvelles applications en
PENDING → validation par l'Admin → monitoring → autorisation séparée de la
remédiation. La découverte ne donne jamais le droit d'exécuter une action.
"""
import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.database.models import Application, ApplicationStatus, Container, Environment, User
from app.integrations.docker import DiscoveredContainer, DockerGateway
from app.modules.incidents.maintenance import archive_replaced, set_maintenance
from app.modules.discovery.schemas import ContainerUpdate, ScanSummary, ValidationRequest

logger = logging.getLogger("recoverai.discovery")

IGNORE_LABEL = "recoverai.ignore"
ENVIRONMENT_LABEL = "recoverai.environment"
# Environnement le plus restrictif tant que l'Admin n'a pas choisi.
DEFAULT_ENVIRONMENT = "production"
REMOVED_STATE = "removed"


def _is_excluded(container: DiscoveredContainer, own_project: str) -> bool:
    return (
        container.compose_project == own_project
        or container.labels.get(IGNORE_LABEL, "").strip().lower() == "true"
    )


def _proposed_environment(containers: list[DiscoveredContainer], environments: dict[str, Environment]) -> Environment:
    for container in containers:
        name = container.labels.get(ENVIRONMENT_LABEL, "").strip().lower()
        if name in environments:
            return environments[name]
    return environments[DEFAULT_ENVIRONMENT]


def _find_container(db: Session, application: Application, discovered: DiscoveredContainer) -> Optional[Container]:
    """Retrouve un conteneur par identifiant Docker, sinon par nom dans la même application.

    Le repli par nom conserve les autorisations quand Compose recrée un conteneur
    (nouvel identifiant Docker, même nom).
    """
    container = db.execute(
        select(Container).where(Container.docker_id == discovered.docker_id)
    ).scalar_one_or_none()
    if container is None and application.id is not None:
        container = db.execute(
            select(Container).where(
                Container.application_id == application.id,
                Container.name == discovered.name,
            )
        ).scalar_one_or_none()
    return container


def run_scan(db: Session, gateway: DockerGateway) -> ScanSummary:
    settings = get_settings()
    discovered = gateway.list_containers()
    now = datetime.now(timezone.utc)
    summary = ScanSummary()

    by_project: dict[str, list[DiscoveredContainer]] = defaultdict(list)
    for item in discovered:
        if item.compose_project is None:
            summary.skipped_standalone += 1
        elif _is_excluded(item, settings.recoverai_compose_project):
            summary.skipped_excluded += 1
        else:
            by_project[item.compose_project].append(item)

    environments = {e.name: e for e in db.execute(select(Environment)).scalars()}
    seen_ids: set[int] = set()

    for project, items in sorted(by_project.items()):
        application = db.execute(
            select(Application).where(Application.compose_project == project)
        ).scalars().first()
        if application is None:
            application = Application(
                name=project,
                compose_project=project,
                environment=_proposed_environment(items, environments),
                status=ApplicationStatus.PENDING,
            )
            db.add(application)
            db.flush()
            summary.applications_created += 1
            logger.info("Nouvelle application découverte : %s (en attente de validation).", project)

        for item in items:
            container = _find_container(db, application, item)
            if container is None:
                container = Container(application=application, docker_id=item.docker_id, name=item.name)
                db.add(container)
                summary.containers_created += 1
            else:
                summary.containers_updated += 1

            if container.docker_id != item.docker_id:
                # Même nom Compose, nouvelle instance. Ne jamais reprendre les
                # mesures de la cible précédente, même si Created est absent.
                container.instance_since = now
            elif container.instance_since is None and item.created_at is not None:
                # Premier scan après migration ou première découverte.
                container.instance_since = min(item.created_at, now)
            container.docker_id = item.docker_id
            container.name = item.name
            container.image = item.image
            container.service_name = item.compose_service
            container.state = item.state
            container.health = item.health
            container.restart_count = item.restart_count
            container.ports = list(item.ports)
            container.labels = dict(item.labels)
            container.last_seen_at = now
            db.flush()
            seen_ids.add(container.id)

    vanished = db.execute(
        select(Container).where(Container.id.not_in(seen_ids), Container.state != REMOVED_STATE)
    ).scalars()
    for container in vanished:
        container.state = REMOVED_STATE
        container.health = None
        summary.containers_removed += 1

    db.flush()
    archive_replaced(db, discovered)
    db.commit()
    logger.info("Scan Docker terminé : %s", summary.model_dump())
    return summary


def _application_query():
    return select(Application).options(
        selectinload(Application.environment),
        selectinload(Application.containers),
    )


def list_pending(db: Session) -> list[Application]:
    stmt = _application_query().where(Application.status == ApplicationStatus.PENDING).order_by(Application.id)
    return list(db.execute(stmt).scalars())


def list_applications(
    db: Session, limit: int, offset: int, status: Optional[ApplicationStatus] = None
) -> tuple[list[Application], int]:
    filters = [Application.status == status] if status else []
    total = db.execute(select(func.count(Application.id)).where(*filters)).scalar_one()
    stmt = _application_query().where(*filters).order_by(Application.id).limit(limit).offset(offset)
    return list(db.execute(stmt).scalars()), total


def get_application(db: Session, application_id: int) -> Application:
    application = db.execute(
        _application_query().where(Application.id == application_id)
    ).scalar_one_or_none()
    if application is None:
        raise ResourceNotFoundException("Application introuvable.")
    return application


def validate_application(db: Session, application: Application, data: ValidationRequest) -> Application:
    if application.status != ApplicationStatus.PENDING:
        raise ConflictException(
            f"Seule une application en attente peut être validée (statut actuel : {application.status.value})."
        )

    if data.environment_id is not None:
        environment = db.get(Environment, data.environment_id)
        if environment is None:
            raise ResourceNotFoundException("Environnement introuvable.")
        application.environment = environment

    if data.decision == "approve":
        application.status = ApplicationStatus.VALIDATED
        if data.enable_monitoring:
            for container in application.containers:
                if container.state != REMOVED_STATE:
                    container.is_monitored = True
    else:
        application.status = ApplicationStatus.REJECTED
        for container in application.containers:
            container.is_monitored = False
            container.is_remediation_allowed = False
            container.is_chaos_target = False

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictException("Une application de ce projet existe déjà dans cet environnement.")
    db.refresh(application)
    logger.info("Application %s : décision %s.", application.name, data.decision)
    return application


def list_containers(
    db: Session, limit: int, offset: int, application_id: Optional[int] = None
) -> tuple[list[Container], int]:
    filters = [Container.application_id == application_id] if application_id else []
    total = db.execute(select(func.count(Container.id)).where(*filters)).scalar_one()
    stmt = select(Container).where(*filters).order_by(Container.id).limit(limit).offset(offset)
    return list(db.execute(stmt).scalars()), total


def get_container(db: Session, container_id: int) -> Container:
    stmt = select(Container).options(selectinload(Container.application)).where(Container.id == container_id)
    container = db.execute(stmt).scalar_one_or_none()
    if container is None:
        raise ResourceNotFoundException("Conteneur introuvable.")
    return container


def update_container(db: Session, container: Container, data: ContainerUpdate, admin: Optional[User] = None) -> Container:
    """Applique les niveaux d'autorisation : découvert → surveillé → remédiation autorisée."""
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    application = container.application
    if "maintenance" in changes:
        db.refresh(application, with_for_update=True)
        db.refresh(container)

    monitored = changes.get("is_monitored", container.is_monitored)
    remediation = changes.get("is_remediation_allowed", container.is_remediation_allowed)
    chaos_target = changes.get("is_chaos_target", container.is_chaos_target)

    if not monitored and "is_remediation_allowed" not in changes:
        remediation = False  # couper le monitoring retire aussi la remédiation

    if (monitored or chaos_target) and application.status != ApplicationStatus.VALIDATED:
        raise ConflictException("L'application doit d'abord être validée par un Admin.")
    if remediation and not monitored:
        raise ConflictException("La remédiation exige que le conteneur soit surveillé.")
    if chaos_target and application.compose_project != get_settings().chaos_lab_compose_project:
        raise ConflictException(
            "Seuls les conteneurs du projet de laboratoire peuvent être des cibles du Chaos Lab."
        )

    maintenance = changes.get("maintenance", container.maintenance)
    if maintenance and not monitored:
        raise ConflictException("La maintenance nécessite la surveillance du conteneur.")
    if maintenance != container.maintenance:
        if admin is None:
            raise ConflictException("Seul un Admin peut déclarer une maintenance.")
        set_maintenance(db, container, maintenance, admin)
    container.is_monitored = monitored
    container.is_remediation_allowed = remediation
    container.is_chaos_target = chaos_target
    if admin is None:
        db.commit()
    else:
        db.flush()
    db.refresh(container)
    logger.info(
        "Conteneur %s : monitored=%s, remediation=%s, chaos_target=%s.",
        container.name, monitored, remediation, chaos_target,
    )
    return container
