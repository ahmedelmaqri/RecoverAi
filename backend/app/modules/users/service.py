"""Règles métier de la gestion des utilisateurs.

Garde-fous (cahier des charges §5.1) :
- un Admin ne peut ni se désactiver ni se supprimer lui-même ;
- il reste toujours au moins un Admin actif (pas de suppression, désactivation
  ou rétrogradation du dernier).
"""
import logging

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.core.security import hash_password
from app.database.models import Role, User
from app.modules.users.schemas import RoleName, UserCounts, UserCreate, UserUpdate

logger = logging.getLogger("recoverai.users")

ADMIN_ROLE = "admin"


def _get_role(db: Session, name: str) -> Role:
    role = db.execute(select(Role).where(Role.name == name)).scalar_one_or_none()
    if role is None:
        raise ResourceNotFoundException(f"Rôle '{name}' introuvable.")
    return role


def _count_active_admins(db: Session) -> int:
    stmt = (
        select(func.count(User.id))
        .join(User.role)
        .where(Role.name == ADMIN_ROLE, User.is_active.is_(True))
    )
    return db.execute(stmt).scalar_one()


def _is_active_admin(user: User) -> bool:
    return user.is_active and user.role is not None and user.role.name == ADMIN_ROLE


def list_users(
    db: Session, limit: int, offset: int, q: str = "", role: RoleName | None = None, is_active: bool | None = None,
) -> tuple[list[User], int, UserCounts]:
    filters = []
    if term := q.strip():
        filters.append(or_(
            User.email.icontains(term, autoescape=True),
            User.full_name.icontains(term, autoescape=True),
        ))
    if role:
        filters.append(Role.name == role)
    if is_active is not None:
        filters.append(User.is_active.is_(is_active))

    count = func.count(User.id)
    total, active, active_admins, matched = db.execute(
        select(
            count,
            count.filter(User.is_active),
            count.filter(User.is_active, Role.name == ADMIN_ROLE),
            count.filter(*filters) if filters else count,
        ).join(User.role)
    ).one()
    stmt = (
        select(User)
        .join(User.role)
        .where(*filters)
        .options(selectinload(User.role))
        .order_by(User.id)
        .limit(limit)
        .offset(offset)
    )
    counts = UserCounts(total=total, active=active, active_admins=active_admins)
    return list(db.execute(stmt).scalars()), matched, counts


def get_user(db: Session, user_id: int) -> User:
    stmt = select(User).options(selectinload(User.role)).where(User.id == user_id)
    user = db.execute(stmt).scalar_one_or_none()
    if user is None:
        raise ResourceNotFoundException("Utilisateur introuvable.")
    return user


def create_user(db: Session, data: UserCreate) -> User:
    if db.execute(select(User.id).where(User.email == data.email)).first():
        raise ConflictException("Un utilisateur avec cet email existe déjà.")

    user = User(
        email=data.email,
        hashed_password=hash_password(data.password),
        full_name=data.full_name,
        is_active=data.is_active,
        role=_get_role(db, data.role),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info("Utilisateur ID %s créé avec le rôle %s.", user.id, data.role)
    return user


def update_user(db: Session, user: User, data: UserUpdate, actor: User) -> User:
    changes = data.model_dump(exclude_unset=True)

    deactivates = changes.get("is_active") is False
    demotes = changes.get("role") not in (None, ADMIN_ROLE)

    if deactivates and user.id == actor.id:
        raise ConflictException("Un administrateur ne peut pas se désactiver lui-même.")
    if (deactivates or demotes) and _is_active_admin(user) and _count_active_admins(db) <= 1:
        raise ConflictException("Impossible : ce compte est le dernier administrateur actif.")

    if "full_name" in changes:
        user.full_name = changes["full_name"]
    if changes.get("role") is not None:
        user.role = _get_role(db, changes["role"])
    if changes.get("is_active") is not None:
        user.is_active = changes["is_active"]
    if changes.get("password") is not None:
        user.hashed_password = hash_password(changes["password"])

    db.commit()
    db.refresh(user)
    logger.info("Utilisateur ID %s modifié (champs : %s).", user.id, ", ".join(sorted(changes)))
    return user


def delete_user(db: Session, user: User, actor: User) -> None:
    if user.id == actor.id:
        raise ConflictException("Un administrateur ne peut pas supprimer son propre compte.")
    if _is_active_admin(user) and _count_active_admins(db) <= 1:
        raise ConflictException("Impossible : ce compte est le dernier administrateur actif.")

    user_id = user.id
    db.delete(user)
    db.commit()
    logger.info("Utilisateur ID %s supprimé.", user_id)
