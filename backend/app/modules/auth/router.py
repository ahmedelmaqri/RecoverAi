from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import get_current_user
from app.core.rate_limit import LoginAttemptLimiter, get_login_limiter
from app.core.security import create_access_token
from app.database import get_db
from app.database.models import User
from app.modules.audit import service as audit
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
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    limiter: Annotated[LoginAttemptLimiter, Depends(get_login_limiter)],
) -> TokenResponse:
    """Authentifie un utilisateur avec son email et son mot de passe.

    Renvoie un jeton d'accès Bearer JWT (durée : JWT_ACCESS_TOKEN_EXPIRE_MINUTES).
    Après trop d'échecs pour un même couple IP + email, renvoie 429.
    """
    client_ip = request.client.host if request.client else "unknown"
    limiter_key = f"{client_ip}|{payload.email}"

    retry_after = limiter.retry_after(limiter_key)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de tentatives de connexion. Réessayez plus tard.",
            headers={"Retry-After": str(retry_after)},
        )

    user = authenticate_user(db, payload.email, payload.password)
    if not user:
        limiter.register_failure(limiter_key)
        audit.record(db, "auth.login_failed", email=payload.email, ip=client_ip)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiants invalides.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    limiter.reset(limiter_key)
    audit.record(db, "auth.login", user, "user", user.id, ip=client_ip)
    db.commit()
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
