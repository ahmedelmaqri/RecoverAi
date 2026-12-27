"""Lot 2.1 — gestion des utilisateurs (Admin uniquement, cahier §5.1)."""
from httpx import AsyncClient
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.database.models import User

NEW_USER = {
    "email": "  Carol@RecoverAI.local ",
    "password": "CarolSecret123!",
    "full_name": "Carol",
    "role": "operator",
}


async def test_requires_authentication(client: AsyncClient):
    response = await client.get("/api/v1/users")
    assert response.status_code == 401


async def test_operator_is_forbidden(client: AsyncClient, operator_headers):
    for method, url in [
        ("GET", "/api/v1/users"),
        ("POST", "/api/v1/users"),
        ("GET", "/api/v1/users/1"),
        ("PATCH", "/api/v1/users/1"),
        ("DELETE", "/api/v1/users/1"),
    ]:
        response = await client.request(method, url, headers=operator_headers, json={})
        assert response.status_code == 403, (method, url)


async def test_list_users_paginated(client: AsyncClient, admin_headers):
    response = await client.get("/api/v1/users?limit=1&offset=1", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 1 and body["offset"] == 1
    assert [u["email"] for u in body["items"]] == ["operator@recoverai.local"]
    assert "hashed_password" not in body["items"][0]


async def test_list_users_rejects_invalid_limit(client: AsyncClient, admin_headers):
    response = await client.get("/api/v1/users?limit=1000", headers=admin_headers)
    assert response.status_code == 422


async def test_user_filters_run_before_pagination_and_counts_stay_global(client, admin_headers):
    payload = {**NEW_USER, "full_name": "Inès 100%", "role": "admin", "is_active": False}
    created = await client.post("/api/v1/users", json=payload, headers=admin_headers)
    assert created.status_code == 201
    for query in ["  INès  ", "CAROL@", "%"]:
        params = {"q": query, "limit": 1}
        page = (await client.get("/api/v1/users", params=params, headers=admin_headers)).json()
        assert page["total"] == 1 and page["items"] == [created.json()]
        assert page["counts"] == {"total": 3, "active": 2, "active_admins": 1}

    for role, active, expected in [("admin", False, 1), ("operator", False, 0), ("admin", True, 1)]:
        params = {"role": role, "is_active": active, "q": "recoverai"}
        page = (await client.get("/api/v1/users", params=params, headers=admin_headers)).json()
        assert page["total"] == len(page["items"]) == expected
        assert all(u["is_active"] is active and u["role"] == role for u in page["items"])
        assert page["counts"] == {"total": 3, "active": 2, "active_admins": 1}


async def test_invalid_user_filters_are_rejected(client, admin_headers):
    for params in [{"role": "unknown"}, {"is_active": "maybe"}, {"q": "x" * 256}]:
        response = await client.get("/api/v1/users", params=params, headers=admin_headers)
        assert response.status_code == 422


async def test_create_user_normalizes_email_and_hashes_password(
    client: AsyncClient, admin_headers, db_session: Session
):
    response = await client.post("/api/v1/users", headers=admin_headers, json=NEW_USER)
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "carol@recoverai.local"
    assert body["role"] == "operator"
    assert body["is_active"] is True

    stored = db_session.get(User, body["id"])
    assert stored.hashed_password != NEW_USER["password"]
    assert verify_password(NEW_USER["password"], stored.hashed_password)


async def test_created_user_can_log_in(client: AsyncClient, admin_headers):
    await client.post("/api/v1/users", headers=admin_headers, json=NEW_USER)
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "carol@recoverai.local", "password": NEW_USER["password"]},
    )
    assert response.status_code == 200


async def test_create_user_duplicate_email_conflict(client: AsyncClient, admin_headers):
    payload = {**NEW_USER, "email": "OPERATOR@recoverai.local"}
    response = await client.post("/api/v1/users", headers=admin_headers, json=payload)
    assert response.status_code == 409


async def test_create_user_validation(client: AsyncClient, admin_headers):
    for payload in [
        {**NEW_USER, "password": "short"},
        {**NEW_USER, "email": "not-an-email"},
        {**NEW_USER, "role": "superuser"},
    ]:
        response = await client.post("/api/v1/users", headers=admin_headers, json=payload)
        assert response.status_code == 422, payload


async def test_get_user_and_not_found(client: AsyncClient, admin_headers, seeded_users):
    operator_id = seeded_users["operator"].id
    response = await client.get(f"/api/v1/users/{operator_id}", headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["full_name"] == "Bob Operator"

    response = await client.get("/api/v1/users/9999", headers=admin_headers)
    assert response.status_code == 404


async def test_update_user_role_status_and_password(
    client: AsyncClient, admin_headers, seeded_users, db_session: Session
):
    operator_id = seeded_users["operator"].id
    response = await client.patch(
        f"/api/v1/users/{operator_id}",
        headers=admin_headers,
        json={"role": "admin", "full_name": "Bob Promoted", "password": "BrandNewSecret123!"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "admin"
    assert body["full_name"] == "Bob Promoted"
    assert verify_password("BrandNewSecret123!", db_session.get(User, operator_id).hashed_password)

    response = await client.patch(
        f"/api/v1/users/{operator_id}", headers=admin_headers, json={"is_active": False}
    )
    assert response.status_code == 200
    assert response.json()["is_active"] is False


async def test_deactivated_user_cannot_log_in(client: AsyncClient, admin_headers, seeded_users):
    operator_id = seeded_users["operator"].id
    await client.patch(f"/api/v1/users/{operator_id}", headers=admin_headers, json={"is_active": False})
    response = await client.post(
        "/api/v1/auth/login",
        json={"email": "operator@recoverai.local", "password": "OperatorSecret123!"},
    )
    assert response.status_code == 401


async def test_admin_cannot_deactivate_self(client: AsyncClient, admin_headers, seeded_users):
    admin_id = seeded_users["admin"].id
    response = await client.patch(
        f"/api/v1/users/{admin_id}", headers=admin_headers, json={"is_active": False}
    )
    assert response.status_code == 409


async def test_last_admin_cannot_be_demoted(client: AsyncClient, admin_headers, seeded_users):
    admin_id = seeded_users["admin"].id
    response = await client.patch(
        f"/api/v1/users/{admin_id}", headers=admin_headers, json={"role": "operator"}
    )
    assert response.status_code == 409


async def test_admin_can_be_demoted_when_another_admin_exists(
    client: AsyncClient, admin_headers, seeded_users
):
    created = await client.post(
        "/api/v1/users", headers=admin_headers, json={**NEW_USER, "role": "admin"}
    )
    second_admin_id = created.json()["id"]
    response = await client.patch(
        f"/api/v1/users/{second_admin_id}", headers=admin_headers, json={"role": "operator"}
    )
    assert response.status_code == 200
    assert response.json()["role"] == "operator"


async def test_delete_user(client: AsyncClient, admin_headers, seeded_users):
    operator_id = seeded_users["operator"].id
    response = await client.delete(f"/api/v1/users/{operator_id}", headers=admin_headers)
    assert response.status_code == 204
    response = await client.get(f"/api/v1/users/{operator_id}", headers=admin_headers)
    assert response.status_code == 404


async def test_admin_cannot_delete_self(client: AsyncClient, admin_headers, seeded_users):
    admin_id = seeded_users["admin"].id
    response = await client.delete(f"/api/v1/users/{admin_id}", headers=admin_headers)
    assert response.status_code == 409


async def test_inactive_admin_can_be_deleted(
    client: AsyncClient, admin_headers, seeded_users, db_session: Session
):
    # Un Admin inactif ne compte pas comme « dernier Admin actif » : il peut être supprimé.
    created = await client.post(
        "/api/v1/users", headers=admin_headers, json={**NEW_USER, "role": "admin", "is_active": False}
    )
    inactive_admin_id = created.json()["id"]
    response = await client.delete(f"/api/v1/users/{inactive_admin_id}", headers=admin_headers)
    assert response.status_code == 204
