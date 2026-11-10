from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import get_current_user
from app.core.security import create_access_token
from app.database import get_db
from app.database.models import User
from app.modules.auth.schemas import (
    LoginRequest,
    LogoutResponse,
    TokenResponse,
    UserMeResponse,
)
from app.modules.auth.service import authenticate_user

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authentification utilisateur et remise du token JWT",
)
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """Authentifie un utilisateur avec son email et son mot de passe.

    Renvoie un jeton d'accès Bearer JWT valable 30 minutes.
    """
    user = authenticate_user(db, payload.email, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiants invalides.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings()
    role_name = user.role.name if user.role else "operator"
    token = create_access_token(user_id=user.id, role=role_name)
    expires_in = settings.jwt_access_token_expire_minutes * 60

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
    )


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Déconnexion utilisateur",
)
def logout(
    current_user: Annotated[User, Depends(get_current_user)],
) -> LogoutResponse:
    """Confirme la fin de session.

    Note : dans cette version basée sur JWT sans persistance d'invalidation serveur,
    la déconnexion effective s'opère par la suppression du jeton côté client.
    """
    return LogoutResponse(message="Déconnexion réussie.")


@router.get(
    "/me",
    response_model=UserMeResponse,
    summary="Consultation du profil connecté",
)
def me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserMeResponse:
    """Retourne le profil et le rôle de l'utilisateur actuellement authentifié."""
    return UserMeResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role.name if current_user.role else "operator",
        is_active=current_user.is_active,
    )
