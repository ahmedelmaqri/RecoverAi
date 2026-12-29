"""Chaos Lab : création, exécution et campagnes de pannes étiquetées (cahier §5.12, §7.3).

Déroulé d'une exécution :
  1. contrôle de la cible (is_chaos_target, projet de laboratoire, service attendu) ;
  2. injection (Docker ou endpoint /faults de lab-api), fault_started_at ;
  3. attente de la durée tirée au hasard ;
  4. procédure d'arrêt garantie, même en cas d'erreur : fin des pannes HTTP,
     redémarrage des conteneurs du lab arrêtés, fault_ended_at ;
  5. attente du retour à la normale (health check 200), recovered_at.
"""
import logging
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.database.models import (
    Application,
    ApplicationStatus,
    ChaosRun,
    ChaosScenario,
    Container,
    Incident,
    RemediationExecution,
    User,
)
from app.integrations.docker.chaos import ChaosActuator
from app.modules.chaos import catalog
from app.modules.chaos.lab_client import LabFaultClient

logger = logging.getLogger("recoverai.chaos")

ACTIVE_STATUSES = ("pending", "running")
# Mesure du MTTR : la panne reste en place jusqu'à la remédiation, au plus ce délai.
WAIT_REMEDIATION_SECONDS = 300.0


@dataclass
class Clock:
    """Horloge et attente injectables (les tests n'attendent jamais pour de vrai)."""

    now: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))
    sleep: Callable[[float], None] = field(default=time.sleep)


# --- Cibles -----------------------------------------------------------------------


def chaos_targets(db: Session) -> list[Container]:
    """Conteneurs autorisés comme cibles : marqués is_chaos_target, dans le projet de laboratoire validé."""
    stmt = (
        select(Container)
        .join(Container.application)
        .where(
            Container.is_chaos_target.is_(True),
            Container.maintenance.is_(False),
            Container.state != "removed",
            Application.status == ApplicationStatus.VALIDATED,
            Application.compose_project == get_settings().chaos_lab_compose_project,
        )
        .order_by(Container.id)
    )
    return list(db.execute(stmt).scalars())


def _check_target(container: Container, scenario: ChaosScenario) -> None:
    application = container.application
    if container.maintenance:
        raise ConflictException("Cible en maintenance.")
    if not container.is_chaos_target:
        raise ConflictException(f"{container.name} n'est pas une cible autorisée du Chaos Lab.")
    if application.compose_project != get_settings().chaos_lab_compose_project:
        raise ConflictException("Seuls les conteneurs du projet de laboratoire peuvent être ciblés.")
    if application.status != ApplicationStatus.VALIDATED:
        raise ConflictException("L'application de laboratoire doit être validée par un Admin.")
    if container.service_name != scenario.target_service:
        raise ConflictException(
            f"Le scénario {scenario.code} vise le service {scenario.target_service}, pas {container.service_name}."
        )


def resolve_target(db: Session, scenario: ChaosScenario, container_id: Optional[int]) -> Container:
    if container_id is not None:
        container = db.get(Container, container_id)
        if container is None:
            raise ResourceNotFoundException("Conteneur introuvable.")
    else:
        candidates = [c for c in chaos_targets(db) if c.service_name == scenario.target_service]
        if not candidates:
            raise ConflictException(
                f"Aucune cible autorisée pour le service {scenario.target_service} : "
                "marquez le conteneur du lab comme cible du Chaos Lab."
            )
        container = candidates[0]
    _check_target(container, scenario)
    return container


# --- Création ---------------------------------------------------------------------


def get_scenario(db: Session, code: str) -> ChaosScenario:
    scenario = db.execute(select(ChaosScenario).where(ChaosScenario.code == code)).scalar_one_or_none()
    if scenario is None or code not in catalog.SCENARIOS_BY_CODE:
        raise ResourceNotFoundException(f"Scénario inconnu : {code}.")
    return scenario


STALE_PENDING_SECONDS = 600


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def expire_stale_runs(db: Session, now: Optional[datetime] = None) -> int:
    """Une exécution jamais prise en charge (worker de chaos arrêté) ne bloque pas le lab indéfiniment."""
    now = now or datetime.now(timezone.utc)
    stale = [
        run
        for run in db.execute(select(ChaosRun).where(ChaosRun.status == "pending")).scalars()
        if (now - _as_utc(run.created_at)).total_seconds() > STALE_PENDING_SECONDS
    ]
    for run in stale:
        run.status = "failed"
        run.error = "jamais prise en charge par le worker de chaos"
    if stale:
        db.commit()
    return len(stale)


def active_run(db: Session) -> Optional[ChaosRun]:
    expire_stale_runs(db)
    return db.execute(
        select(ChaosRun).where(ChaosRun.status.in_(ACTIVE_STATUSES)).order_by(ChaosRun.id).limit(1)
    ).scalar_one_or_none()


def create_run(
    db: Session,
    scenario_code: str,
    *,
    container_id: Optional[int] = None,
    seed: Optional[int] = None,
    requested_by: Optional[User] = None,
    campaign: Optional[str] = None,
    wait_remediation: bool = False,
) -> ChaosRun:
    scenario = get_scenario(db, scenario_code)
    container = resolve_target(db, scenario, container_id)
    running = active_run(db)
    if running is not None:
        raise ConflictException(f"Une panne est déjà en cours (exécution {running.id}) : une seule à la fois.")

    seed = seed if seed is not None else random.SystemRandom().randrange(2**31)
    duration, params = catalog.draw_parameters(catalog.SCENARIOS_BY_CODE[scenario.code], seed)
    if wait_remediation:
        duration, params = WAIT_REMEDIATION_SECONDS, {**params, "wait_remediation": True}
    run = ChaosRun(
        scenario_id=scenario.id,
        container_id=container.id,
        requested_by_id=requested_by.id if requested_by else None,
        campaign=campaign,
        label=scenario.label,
        status="pending",
        seed=seed,
        duration_seconds=duration,
        parameters=params,
        created_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    logger.info("Exécution %s créée : %s sur %s (%s s, %s).", run.id, scenario.code, container.name, duration, params)
    return run


# --- Exécution --------------------------------------------------------------------


def _inject(run: ChaosRun, actuator: ChaosActuator, lab: LabFaultClient) -> None:
    method = run.scenario.method
    params = run.parameters or {}
    duration = run.duration_seconds
    if method == catalog.DOCKER_KILL:
        actuator.kill(run.container.docker_id)
    elif method == catalog.DOCKER_STOP:
        actuator.stop(run.container.docker_id)
    elif method == catalog.LAB_CPU:
        lab.start_cpu(params["workers"], duration)
    elif method == catalog.LAB_MEMORY:
        lab.start_memory(params["mb_per_step"], params["step_seconds"], duration)
    elif method == catalog.LAB_ERRORS:
        lab.start_errors(params["error_rate"], duration)
    else:  # pragma: no cover - catalogue fermé
        raise ValueError(f"Méthode d'injection inconnue : {method}")


def _lab_containers(db: Session, run: ChaosRun) -> list[Container]:
    """Cibles du même projet de laboratoire, base de données d'abord (lab-api en dépend)."""
    containers = [c for c in chaos_targets(db) if c.application_id == run.container.application_id]
    return sorted(containers, key=lambda c: (c.service_name != catalog.DB_SERVICE, c.id))


def restore_lab(db: Session, run: ChaosRun, actuator: ChaosActuator, lab: LabFaultClient) -> list[str]:
    """Procédure d'arrêt garantie : chaque étape est tentée même si une autre échoue."""
    problems: list[str] = []
    for container in _lab_containers(db, run):
        try:
            if actuator.state(container.docker_id) != "running":
                actuator.start(container.docker_id)
                logger.info("Chaos : %s redémarré.", container.name)
        except Exception as exc:  # noqa: BLE001 - on continue la restauration
            problems.append(f"start {container.name}: {exc}")
    try:
        lab.reset()
    except Exception as exc:  # noqa: BLE001
        # lab-api vient peut-être de redémarrer : ses pannes HTTP sont déjà effacées.
        logger.info("Chaos : reset des pannes HTTP non confirmé (%s).", exc)
    return problems


def _wait_recovery(lab: LabFaultClient, clock: Clock, timeout: float, poll: float = 3.0) -> bool:
    waited = 0.0
    while waited <= timeout:
        if lab.healthy():
            return True
        clock.sleep(poll)
        waited += poll
    return False


def _hold(db: Session, run: ChaosRun, clock: Clock, poll: float = 3.0) -> None:
    """Maintient la panne : durée tirée au hasard, ou jusqu'au rétablissement par RecoverAI."""
    if not (run.parameters or {}).get("wait_remediation"):
        clock.sleep(run.duration_seconds)
        return
    waited = 0.0
    while waited < run.duration_seconds:
        clock.sleep(poll)
        waited += poll
        recovered = db.execute(
            select(RemediationExecution.id)
            .join(RemediationExecution.incident)
            .where(
                Incident.application_id == run.container.application_id,
                RemediationExecution.status == "SERVICE_RECOVERED",
                RemediationExecution.recovered_at >= run.fault_started_at,
            )
            .limit(1)
        ).first()
        db.rollback()  # termine la transaction de lecture : la suivante voit les nouvelles données
        if recovered:
            logger.info("Chaos : exécution %s rétablie par RecoverAI.", run.id)
            return


def execute_run(
    db: Session,
    run_id: int,
    actuator: ChaosActuator,
    lab: LabFaultClient,
    clock: Optional[Clock] = None,
) -> ChaosRun:
    clock = clock or Clock()
    run = db.get(ChaosRun, run_id)
    if run is None:
        raise ResourceNotFoundException(f"Exécution {run_id} introuvable.")
    if run.status != "pending":
        raise ConflictException(f"L'exécution {run_id} est déjà {run.status}.")

    errors: list[str] = []
    try:
        _check_target(run.container, run.scenario)
        run.status = "running"
        run.fault_started_at = clock.now()
        db.commit()
        _inject(run, actuator, lab)
        logger.info("Chaos : panne %s injectée (exécution %s).", run.scenario.code, run.id)
        _hold(db, run, clock)
    except Exception as exc:  # noqa: BLE001 - la restauration doit toujours avoir lieu
        errors.append(f"{type(exc).__name__}: {exc}")
        logger.exception("Chaos : échec de l'exécution %s.", run.id)
    finally:
        errors.extend(restore_lab(db, run, actuator, lab))
        run.fault_ended_at = clock.now()
        db.commit()

    if _wait_recovery(lab, clock, get_settings().chaos_recovery_timeout_seconds):
        run.recovered_at = clock.now()
    else:
        errors.append("le lab n'est pas redevenu sain dans le délai imparti")
    run.status = "failed" if errors else "completed"
    run.error = "; ".join(errors)[:500] or None
    db.commit()
    db.refresh(run)
    logger.info("Chaos : exécution %s terminée (%s).", run.id, run.status)
    return run


# --- Campagnes --------------------------------------------------------------------


@dataclass
class CampaignPlan:
    name: str
    seed: int
    # (code du scénario, graine de l'exécution, pause qui suit en secondes)
    steps: list[tuple[str, int, float]]


def plan_campaign(
    per_scenario: int,
    seed: int,
    cooldown_bounds: tuple[float, float] = (240.0, 360.0),
    codes: Optional[list[str]] = None,
    name: Optional[str] = None,
) -> CampaignPlan:
    """Ordre aléatoire mais reproductible : même graine, même campagne."""
    codes = codes or [spec.code for spec in catalog.SCENARIOS]
    unknown = set(codes) - set(catalog.SCENARIOS_BY_CODE)
    if unknown:
        raise ValueError(f"Scénarios inconnus : {sorted(unknown)}")
    rng = random.Random(seed)
    order = [code for code in codes for _ in range(per_scenario)]
    rng.shuffle(order)
    steps = [(code, rng.randrange(2**31), round(rng.uniform(*cooldown_bounds), 1)) for code in order]
    return CampaignPlan(name=name or f"campaign-seed{seed}", seed=seed, steps=steps)


def run_campaign(
    db: Session,
    plan: CampaignPlan,
    actuator: ChaosActuator,
    lab: LabFaultClient,
    clock: Optional[Clock] = None,
    initial_baseline_seconds: float = 0.0,
    wait_remediation: bool = False,
) -> list[ChaosRun]:
    """Enchaîne les pannes ; les pauses entre elles fournissent le fonctionnement normal sous charge."""
    clock = clock or Clock()
    if initial_baseline_seconds:
        logger.info("Campagne %s : %s s de fonctionnement normal avant la première panne.", plan.name, initial_baseline_seconds)
        clock.sleep(initial_baseline_seconds)
    runs = []
    for index, (code, run_seed, cooldown) in enumerate(plan.steps, start=1):
        logger.info("Campagne %s : panne %s/%s (%s).", plan.name, index, len(plan.steps), code)
        run = create_run(db, code, seed=run_seed, campaign=plan.name, wait_remediation=wait_remediation)
        runs.append(execute_run(db, run.id, actuator, lab, clock))
        clock.sleep(cooldown)
    return runs
