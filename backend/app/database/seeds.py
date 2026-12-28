"""Initialisation reproductible et idempotente des données de base (rôles, environnements)."""
import logging
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.chaos import ChaosScenario
from app.database.models.environment import Environment
from app.database.models.remediation import RemediationAction
from app.database.models.role import Role

logger = logging.getLogger("recoverai.seeds")

DEFAULT_ROLES = [
    {
        "name": "admin",
        "description": "Administrateur système : gestion des utilisateurs, politiques, validation et approbations.",
    },
    {
        "name": "operator",
        "description": "Opérateur : consultation des métriques, incidents et demande de remédiations.",
    },
]

DEFAULT_ENVIRONMENTS = [
    {
        "name": "development",
        "description": "Environnement de développement local et bac à sable.",
        "is_production": False,
        "auto_remediate_low_risk": True,
    },
    {
        "name": "testing",
        "description": "Environnement de test, validation et intégration.",
        "is_production": False,
        "auto_remediate_low_risk": True,
    },
    {
        "name": "production",
        "description": "Environnement de production avec exigences de sécurité strictes et approbations obligatoires.",
        "is_production": True,
        "auto_remediate_low_risk": False,
    },
]


def seed_roles(session: Session) -> dict[str, Role]:
    """Initialise les rôles de manière idempotente (aucune duplication)."""
    roles_by_name = {}
    for role_data in DEFAULT_ROLES:
        stmt = select(Role).where(Role.name == role_data["name"])
        existing = session.execute(stmt).scalar_one_or_none()
        if existing is None:
            new_role = Role(name=role_data["name"], description=role_data["description"])
            session.add(new_role)
            session.flush()
            roles_by_name[role_data["name"]] = new_role
            logger.info("Rôle créé : %s", role_data["name"])
        else:
            roles_by_name[role_data["name"]] = existing
    return roles_by_name


def seed_environments(session: Session) -> dict[str, Environment]:
    """Initialise les environnements de manière idempotente (aucune duplication)."""
    envs_by_name = {}
    for env_data in DEFAULT_ENVIRONMENTS:
        stmt = select(Environment).where(Environment.name == env_data["name"])
        existing = session.execute(stmt).scalar_one_or_none()
        if existing is None:
            new_env = Environment(
                name=env_data["name"],
                description=env_data["description"],
                is_production=env_data["is_production"],
                auto_remediate_low_risk=env_data["auto_remediate_low_risk"],
            )
            session.add(new_env)
            session.flush()
            envs_by_name[env_data["name"]] = new_env
            logger.info("Environnement créé : %s", env_data["name"])
        else:
            envs_by_name[env_data["name"]] = existing
    return envs_by_name


def seed_chaos_scenarios(session: Session) -> dict[str, ChaosScenario]:
    """Synchronise la table des scénarios avec le catalogue fermé du code (idempotent)."""
    from app.modules.chaos.catalog import SCENARIOS

    by_code = {}
    for spec in SCENARIOS:
        scenario = session.execute(
            select(ChaosScenario).where(ChaosScenario.code == spec.code)
        ).scalar_one_or_none()
        if scenario is None:
            scenario = ChaosScenario(code=spec.code)
            session.add(scenario)
            logger.info("Scénario de chaos créé : %s", spec.code)
        scenario.label = spec.label
        scenario.name = spec.name
        scenario.description = spec.description
        scenario.target_service = spec.target_service
        scenario.method = spec.method
        scenario.min_duration_seconds = spec.min_duration_seconds
        scenario.max_duration_seconds = spec.max_duration_seconds
        scenario.parameter_bounds = {k: list(v) for k, v in spec.parameter_bounds.items()}
        by_code[spec.code] = scenario
    session.flush()
    return by_code


def seed_remediation_actions(session: Session) -> dict[str, RemediationAction]:
    """Synchronise la table des actions avec le catalogue fermé du code (idempotent)."""
    from app.modules.remediation.catalog import ACTIONS

    by_code = {}
    for spec in ACTIONS:
        action = session.execute(
            select(RemediationAction).where(RemediationAction.code == spec.code)
        ).scalar_one_or_none()
        if action is None:
            action = RemediationAction(code=spec.code)
            session.add(action)
            logger.info("Action de remédiation créée : %s", spec.code)
        action.name = spec.name
        action.description = spec.description
        action.risk_level = spec.risk_level
        action.preconditions = spec.preconditions
        action.timeout_seconds = spec.timeout_seconds
        action.max_attempts = spec.max_attempts
        by_code[spec.code] = action
    session.flush()
    return by_code


def init_db_seeds(session: Session) -> None:
    """Exécute tous les seeds idempotents."""
    seed_roles(session)
    seed_environments(session)
    seed_chaos_scenarios(session)
    seed_remediation_actions(session)
    session.commit()
