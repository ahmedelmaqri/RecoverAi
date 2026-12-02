"""Lot 2.1 — environnements et politique de remédiation (cahier §5.2)."""
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import Environment

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic" / "versions" / "b2c4e6f80a12_add_environment_remediation_policy.py"
)


def _env_id(db: Session, name: str) -> int:
    return db.execute(select(Environment.id).where(Environment.name == name)).scalar_one()


async def test_requires_authentication(client: AsyncClient):
    response = await client.get("/api/v1/environments")
    assert response.status_code == 401


async def test_operator_can_read_policies(client: AsyncClient, operator_headers):
    response = await client.get("/api/v1/environments", headers=operator_headers)
    assert response.status_code == 200
    policies = {e["name"]: e["policy"] for e in response.json()}
    assert policies == {
        "development": {"low_risk": "automatic", "high_risk": "approval"},
        "testing": {"low_risk": "automatic", "high_risk": "approval"},
        "production": {"low_risk": "approval", "high_risk": "admin_approval"},
    }


async def test_get_environment_and_not_found(client: AsyncClient, operator_headers, db_session):
    env_id = _env_id(db_session, "production")
    response = await client.get(f"/api/v1/environments/{env_id}", headers=operator_headers)
    assert response.status_code == 200
    assert response.json()["is_production"] is True

    response = await client.get("/api/v1/environments/9999", headers=operator_headers)
    assert response.status_code == 404


async def test_operator_cannot_update(client: AsyncClient, operator_headers, db_session):
    env_id = _env_id(db_session, "development")
    response = await client.patch(
        f"/api/v1/environments/{env_id}", headers=operator_headers, json={"description": "x"}
    )
    assert response.status_code == 403


async def test_admin_can_disable_auto_remediation(client: AsyncClient, admin_headers, db_session):
    env_id = _env_id(db_session, "testing")
    response = await client.patch(
        f"/api/v1/environments/{env_id}",
        headers=admin_headers,
        json={"auto_remediate_low_risk": False, "description": "Recette"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["description"] == "Recette"
    assert body["policy"] == {"low_risk": "approval", "high_risk": "approval"}


async def test_production_can_never_be_automatic(client: AsyncClient, admin_headers, db_session):
    env_id = _env_id(db_session, "production")
    response = await client.patch(
        f"/api/v1/environments/{env_id}",
        headers=admin_headers,
        json={"auto_remediate_low_risk": True},
    )
    assert response.status_code == 409
    db_session.expire_all()
    assert db_session.get(Environment, env_id).auto_remediate_low_risk is False


async def test_name_and_production_flag_are_not_writable(
    client: AsyncClient, admin_headers, db_session
):
    env_id = _env_id(db_session, "development")
    response = await client.patch(
        f"/api/v1/environments/{env_id}",
        headers=admin_headers,
        json={"name": "production", "is_production": True},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "development"
    assert response.json()["is_production"] is False


def test_production_auto_remediation_rejected_by_database(db_session: Session):
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO environments (name, is_production, auto_remediate_low_risk) "
                "VALUES ('production', true, true)"
            )
        )
        db_session.flush()
    db_session.rollback()


def test_policy_constraint_matches_migration():
    constraint = next(
        c for c in Environment.__table__.constraints
        if c.name == "chk_environment_production_no_auto_remediation"
    )
    assert str(constraint.sqltext) in MIGRATION.read_text(encoding="utf-8")
