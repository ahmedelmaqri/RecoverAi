"""Lot 6 — journal d'audit : Admin seulement, jamais modifiable (cahier §5.11)."""
import pytest

from app.database.models import AuditLog, AuditLogImmutableError
from app.main import app
from app.modules.audit import service

URL = "/api/v1/audit-logs"


def test_entries_cannot_be_changed_or_deleted(db_session):
    entry = service.record(db_session, "test.action", value=1)
    db_session.commit()
    entry.action = "autre"
    with pytest.raises(AuditLogImmutableError):
        db_session.commit()
    db_session.rollback()
    db_session.delete(entry)
    with pytest.raises(AuditLogImmutableError):
        db_session.commit()
    db_session.rollback()
    assert db_session.get(AuditLog, entry.id).action == "test.action"


async def test_reading_is_admin_only(client, admin_headers, operator_headers):
    assert (await client.get(URL)).status_code == 401
    assert (await client.get(URL, headers=operator_headers)).status_code == 403
    assert (await client.get(URL, headers=admin_headers)).status_code == 200


def test_no_route_modifies_the_log():
    methods = {m for path, item in app.openapi()["paths"].items() if "audit" in path for m in item}
    assert methods == {"get"}


async def test_login_and_user_changes_are_recorded_without_password(client, admin_headers):
    for password in ("mauvais-mot-de-passe", "AdminSecret123!"):
        await client.post("/api/v1/auth/login", json={"email": "admin@recoverai.local", "password": password})
    new = {"email": "new@recoverai.local", "password": "NewSecret123!", "full_name": "New User", "role": "operator"}
    created = await client.post("/api/v1/users", json=new, headers=admin_headers)
    assert created.status_code == 201, created.text
    page = (await client.get(URL, headers=admin_headers))
    actions = [e["action"] for e in page.json()["items"]]
    assert actions == ["user.created", "auth.login", "auth.login_failed"]
    assert "Secret123" not in page.text and "mauvais" not in page.text
    only = (await client.get(URL + "?action=auth.login", headers=admin_headers)).json()
    assert only["total"] == 1 and only["items"][0]["user_email"] == "admin@recoverai.local"
