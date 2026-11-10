import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.database.models import Role, User

logger = logging.getLogger("recoverai.auth")


def authenticate_user(
    db: Session,
    email: str,
    password: str,
) -> Optional[User]:
    """Authentifie un utilisateur via email et mot de passe.

    Retourne l'objet User si les identifiants sont corrects et le compte actif, sinon None.
    Ne logue jamais de mot de passe en clair.
    """
    stmt = (
        select(User)
        .options(selectinload(User.role))
        .where(User.email == email.strip().lower())
    )
    user = db.execute(stmt).scalar_one_or_none()

    if user is None:
        logger.warning("Tentative de connexion avec un compte inexistant.")
        return None

    if not verify_password(password, user.hashed_password):
        logger.warning("Mot de passe incorrect pour le compte utilisateur ID %s.", user.id)
        return None

    if not user.is_active:
        logger.warning("Tentative de connexion sur un compte inactif ID %s.", user.id)
        return None

    return user


def create_initial_admin(db: Session) -> Optional[User]:
    """Crée un compte Administrateur initial si configuré via l'environnement et inexistant.

    Aucun mot de passe codé en dur : repose exclusivement sur INITIAL_ADMIN_EMAIL
    et INITIAL_ADMIN_PASSWORD de la configuration.
    Idempotent : ne fait rien si le compte existe déjà.
    """
    settings = get_settings()

    if not settings.initial_admin_email or not settings.initial_admin_password:
        return None

    admin_email = settings.initial_admin_email.strip().lower()

    stmt = select(User).where(User.email == admin_email)
    existing = db.execute(stmt).scalar_one_or_none()
    if existing:
        return existing

    # Récupérer le rôle admin
    role_stmt = select(Role).where(Role.name == "admin")
    admin_role = db.execute(role_stmt).scalar_one_or_none()
    if not admin_role:
        logger.error("Impossible de créer l'admin initial : rôle 'admin' non trouvé en BDD.")
        return None

    new_admin = User(
        email=admin_email,
        hashed_password=hash_password(settings.initial_admin_password),
        full_name="System Administrator",
        is_active=True,
        role_id=admin_role.id,
    )
    db.add(new_admin)
    db.commit()
    db.refresh(new_admin)
    logger.info("Compte administrateur initial provisionné pour %s.", admin_email)
    return new_admin
