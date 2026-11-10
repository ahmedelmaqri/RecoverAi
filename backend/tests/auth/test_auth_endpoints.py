from datetime import timedelta
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends
from httpx import AsyncClient
from sqlalchemy.orm import Session

from app.core.permissions import require_admin, require_operator_or_admin
from app.core.security import create_access_token, hash_password
from app.database.models import Role, User
from app.main import app

# Routeur de test pour valider les dépendances RBAC
rbac_test_router = APIRouter(prefix="/test-rbac", tags=["Test RBAC"])


@rbac_test_router.get("/admin-only")
def admin_only_endpoint(current_user: Annotated[User, Depends(require_admin)]):
    return {"message": "Bienvenue Admin", "user_id": current_user.id}


@rbac_test_router.get("/operator-or-admin")
def operator_or_admin_endpoint(current_user: Annotated[User, Depends(require_operator_or_admin)]):
    return {"message": "Bienvenue Membre", "role": current_user.role.name}


# Inclusion du routeur RBAC de test dans l'app
app.include_router(rbac_test_router)


@pytest.fixture
def setup_users(db_session: Session):
    """Crée des rôles et utilisateurs de test (Admin, Operator, Inactif)."""
    admin_role = Role(name="admin", description="Administrateur")
    operator_role = Role(name="operator", description="Opérateur")
    db_session.add_all([admin_role, operator_role])
    db_session.commit()

    admin_user = User(
        email="admin@recoverai.local",
        hashed_password=hash_password("AdminSecret123!"),
        full_name="Alice Admin",
        is_active=True,
        role_id=admin_role.id,
    )
    operator_user = User(
        email="operator@recoverai.local",
        hashed_password=hash_password("OperatorSecret123!"),
        full_name="Bob Operator",
        is_active=True,
        role_id=operator_role.id,
    )
    inactive_user = User(
        email="inactive@recoverai.local",
        hashed_password=hash_password("InactiveSecret123!"),
        full_name="Charlie Inactive",
        is_active=False,
        role_id=operator_role.id,
    )
    db_session.add_all([admin_user, operator_user, inactive_user])
    db_session.commit()
    db_session.refresh(admin_user)
    db_session.refresh(operator_user)
    db_session.refresh(inactive_user)

    return {
        "admin": admin_user,
        "operator": operator_user,
        "inactive": inactive_user,
    }


@pytest.mark.asyncio
async def test_login_admin_success(client: AsyncClient, setup_users):
    """Vérifie la connexion réussie d'un compte Administrateur."""
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@recoverai.local", "password": "AdminSecret123!"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 1800


@pytest.mark.asyncio
async def test_login_operator_success(client: AsyncClient, setup_users):
    """Vérifie la connexion réussie d'un compte Opérateur."""
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "operator@recoverai.local", "password": "OperatorSecret123!"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient, setup_users):
    """Vérifie le rejet d'un mot de passe erroné avec une erreur 401 générique."""
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@recoverai.local", "password": "WrongPassword123!"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Identifiants invalides."


@pytest.mark.asyncio
async def test_login_nonexistent_user(client: AsyncClient, setup_users):
    """Vérifie le rejet d'un utilisateur inexistant avec la même erreur 401 générique."""
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "ghost@recoverai.local", "password": "SomePassword123!"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Identifiants invalides."


@pytest.mark.asyncio
async def test_login_inactive_user(client: AsyncClient, setup_users):
    """Vérifie le rejet d'un utilisateur inactif avec une erreur 401."""
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@recoverai.local", "password": "InactiveSecret123!"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Identifiants invalides."


@pytest.mark.asyncio
async def test_get_me_with_valid_token(client: AsyncClient, setup_users):
    """Vérifie que l'endpoint /me renvoie le profil et le rôle avec un token valide."""
    admin = setup_users["admin"]
    token = create_access_token(user_id=admin.id, role="admin")

    response = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == admin.id
    assert data["email"] == "admin@recoverai.local"
    assert data["role"] == "admin"
    assert data["is_active"] is True


@pytest.mark.asyncio
async def test_get_me_without_token(client: AsyncClient, setup_users):
    """Vérifie le rejet d'un appel à /me sans jeton Bearer."""
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_get_me_with_expired_token(client: AsyncClient, setup_users):
    """Vérifie le rejet d'un appel à /me avec un jeton expiré."""
    admin = setup_users["admin"]
    expired_token = create_access_token(
        user_id=admin.id,
        role="admin",
        expires_delta=timedelta(seconds=-10),
    )

    response = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_logout_endpoint(client: AsyncClient, setup_users):
    """Vérifie que /logout retourne une confirmation réussie pour un utilisateur authentifié."""
    admin = setup_users["admin"]
    token = create_access_token(user_id=admin.id, role="admin")

    response = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["message"] == "Déconnexion réussie."


@pytest.mark.asyncio
async def test_rbac_admin_allowed_on_admin_endpoint(client: AsyncClient, setup_users):
    """Vérifie qu'un compte Admin a accès à une route protégée require_admin."""
    admin = setup_users["admin"]
    token = create_access_token(user_id=admin.id, role="admin")

    response = await client.get(
        "/test-rbac/admin-only",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["user_id"] == admin.id


@pytest.mark.asyncio
async def test_rbac_operator_forbidden_on_admin_endpoint(client: AsyncClient, setup_users):
    """Vérifie qu'un compte Operator reçoit HTTP 403 Forbidden sur une route require_admin."""
    operator = setup_users["operator"]
    token = create_access_token(user_id=operator.id, role="operator")

    response = await client.get(
        "/test-rbac/admin-only",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Permissions insuffisantes pour effectuer cette opération."


@pytest.mark.asyncio
async def test_rbac_operator_allowed_on_common_endpoint(client: AsyncClient, setup_users):
    """Vérifie qu'un compte Operator a accès à une route require_operator_or_admin."""
    operator = setup_users["operator"]
    token = create_access_token(user_id=operator.id, role="operator")

    response = await client.get(
        "/test-rbac/operator-or-admin",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["role"] == "operator"
