"""Environnements et politique de remédiation (cahier des charges §5.2).

| Risque | Development / Testing          | Production                    |
|--------|--------------------------------|-------------------------------|
| Faible | automatique (désactivable)     | approbation                   |
| Élevé  | approbation                    | approbation Admin obligatoire |

Seule la ligne « faible risque » hors production est réglable. La production ne peut
jamais passer en automatique (vérifié ici et par une contrainte CHECK en base).
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.database.models import Environment
from app.modules.environments.schemas import EnvironmentUpdate, RemediationPolicy

logger = logging.getLogger("recoverai.environments")


def policy_for(environment: Environment) -> RemediationPolicy:
    if environment.is_production:
        return RemediationPolicy(low_risk="approval", high_risk="admin_approval")
    return RemediationPolicy(
        low_risk="automatic" if environment.auto_remediate_low_risk else "approval",
        high_risk="approval",
    )


def list_environments(db: Session) -> list[Environment]:
    stmt = select(Environment).options(selectinload(Environment.applications)).order_by(Environment.id)
    return list(db.scalars(stmt))


def get_environment(db: Session, environment_id: int) -> Environment:
    environment = db.get(Environment, environment_id)
    if environment is None:
        raise ResourceNotFoundException("Environnement introuvable.")
    return environment


def update_environment(db: Session, environment: Environment, data: EnvironmentUpdate) -> Environment:
    changes = data.model_dump(exclude_unset=True)

    if changes.get("auto_remediate_low_risk") and environment.is_production:
        raise ConflictException(
            "La production exige toujours une approbation : remédiation automatique interdite."
        )

    if "description" in changes:
        environment.description = changes["description"]
    if changes.get("auto_remediate_low_risk") is not None:
        environment.auto_remediate_low_risk = changes["auto_remediate_low_risk"]

    # Le routeur valide la politique et sa trace d'audit dans la même transaction.
    db.flush()
    db.refresh(environment)
    logger.info("Environnement %s modifié (champs : %s).", environment.name, ", ".join(sorted(changes)))
    return environment
