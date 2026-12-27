from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.pagination import PaginationParams
from app.core.permissions import require_admin
from app.database import get_db
from app.database.models import User
from app.modules.audit import service as audit
from app.modules.users import service
from app.modules.users.schemas import RoleName, UserCreate, UserPage, UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["Users"])

AdminUser = Annotated[User, Depends(require_admin)]
DbSession = Annotated[Session, Depends(get_db)]


def _to_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.name,
        is_active=user.is_active,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


@router.get("", response_model=UserPage, summary="Lister les utilisateurs")
def list_users(
    _: AdminUser,
    db: DbSession,
    pagination: Annotated[PaginationParams, Depends()],
    q: Annotated[str, Query(max_length=255)] = "",
    role: RoleName | None = None,
    is_active: bool | None = None,
) -> UserPage:
    users, total, counts = service.list_users(db, pagination.limit, pagination.offset, q, role, is_active)
    return UserPage(
        counts=counts,
        items=[_to_response(u) for u in users],
        total=total,
        limit=pagination.limit,
        offset=pagination.offset,
    )


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un utilisateur",
)
def create_user(payload: UserCreate, actor: AdminUser, db: DbSession) -> UserResponse:
    user = service.create_user(db, payload)
    audit.record(db, "user.created", actor, "user", user.id, email=user.email, role=user.role.name)
    db.commit()
    return _to_response(user)


@router.get("/{user_id}", response_model=UserResponse, summary="Consulter un utilisateur")
def get_user(user_id: int, _: AdminUser, db: DbSession) -> UserResponse:
    return _to_response(service.get_user(db, user_id))


@router.patch("/{user_id}", response_model=UserResponse, summary="Modifier un utilisateur")
def update_user(user_id: int, payload: UserUpdate, actor: AdminUser, db: DbSession) -> UserResponse:
    user = service.get_user(db, user_id)
    user = service.update_user(db, user, payload, actor)
    # Noms des champs seulement : jamais de mot de passe dans le journal.
    audit.record(db, "user.updated", actor, "user", user.id, fields=sorted(payload.model_fields_set))
    db.commit()
    return _to_response(user)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer un utilisateur",
)
def delete_user(user_id: int, actor: AdminUser, db: DbSession) -> Response:
    user = service.get_user(db, user_id)
    email = user.email
    service.delete_user(db, user, actor)
    audit.record(db, "user.deleted", actor, "user", user_id, email=email)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
