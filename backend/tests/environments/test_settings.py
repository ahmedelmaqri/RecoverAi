"""Réglages publics, modifications administratives et propagation aux collectes."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import select

from app.database.models import Application, AuditLog, Environment
from app.modules.ml.dataset import collection_history, summarize
from app.modules.ml.detection_eval import interval_at
from app.modules.settings.service import read_preferences
from app.workers.celery_app import CollectionSchedule

URL = "/api/v1/settings"


async def test_preferences_permissions_and_public_fields(client, admin_headers, operator_headers):
    assert (await client.get(URL)).status_code == 401
    prefs = (await client.get(URL, headers=operator_headers)).json()
    assert prefs == {
        "collection_interval_seconds": 15, "remediation_verify_seconds": 60,
        "cpu_threshold": 90, "memory_threshold": 90, "notifications_enabled": True,
    }
    assert (await client.patch(URL, headers=operator_headers, json={"cpu_threshold": 70})).status_code == 403
    for body in [
        {"collection_interval_seconds": 4}, {"collection_interval_seconds": 61}, {"cpu_threshold": 0},
        {"memory_threshold": 101}, {"notifications_enabled": 1}, {"cpu_threshold": None},
        {"remediation_verify_seconds": 9}, {"remediation_verify_seconds": 601}, {"debug": True},
    ]:
        assert (await client.patch(URL, headers=admin_headers, json=body)).status_code == 422
    assert (await client.get(URL, headers=admin_headers)).json() == prefs


async def test_partial_changes_persist_and_are_audited(client, db_session, admin_headers, operator_headers):
    changes = {"memory_threshold": 80, "cpu_threshold": 75, "notifications_enabled": False}
    assert (await client.patch(URL, headers=admin_headers, json=changes)).status_code == 200
    await client.patch(URL, headers=admin_headers, json={"remediation_verify_seconds": 30})
    db_session.expire_all()
    result = (await client.get(URL, headers=operator_headers)).json()
    assert result == {**changes, "remediation_verify_seconds": 30, "collection_interval_seconds": 15}
    assert read_preferences(db_session).notifications_enabled is False
    logs = list(db_session.scalars(select(AuditLog).where(AuditLog.action == "settings.updated").order_by(AuditLog.id)))
    assert [e.details for e in logs] == [changes, {"remediation_verify_seconds": 30}]
    assert all(e.user_id for e in logs)


async def test_beat_reloads_cadence_and_export_preserves_past_intervals(client, admin_headers, db_session):
    now = datetime.now(timezone.utc)
    timer = CollectionSchedule(15, nowfun=lambda: now)
    with patch("app.workers.celery_app.SessionLocal") as sessions:
        sessions.return_value.__enter__.return_value = db_session
        last = now - timedelta(seconds=10)
        assert not timer.is_due(last).is_due
        await client.patch(URL, headers=admin_headers, json={"collection_interval_seconds": 5})
        assert timer.is_due(last).is_due
        await client.patch(URL, headers=admin_headers, json={"collection_interval_seconds": 60})
        assert not timer.is_due(last).is_due
        assert timer.is_due(now - timedelta(seconds=60)).is_due
    history = collection_history(db_session)
    first, second = [datetime.fromisoformat(item["at"]) for item in history]
    assert interval_at(first, history, 60) == 5
    rows = [{"label": "NORMAL", "window_end": t.isoformat()} for t in [first - timedelta(seconds=1), first, second]]
    assert summarize(rows, [], history)["normal_hours"] == round((15 + 5 + 60) / 3600, 2)


async def test_environment_lists_linked_applications_and_records_policy(client, admin_headers, operator_headers, db_session):
    env = db_session.scalar(select(Environment).where(Environment.name == "testing"))
    app = Application(name="Test API", environment_id=env.id)
    db_session.add(app)
    db_session.commit()
    url = f"/api/v1/environments/{env.id}"
    response = await client.get(url, headers=operator_headers)
    assert response.json()["applications"] == [{"id": app.id, "name": app.name, "status": "PENDING"}]
    await client.patch(url, headers=admin_headers, json={"auto_remediate_low_risk": False})
    entry = db_session.scalar(select(AuditLog).where(AuditLog.action == "environment.updated"))
    assert entry.details == {"environment": "testing", "auto_remediate_low_risk": False}
