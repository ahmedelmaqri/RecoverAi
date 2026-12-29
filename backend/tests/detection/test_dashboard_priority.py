"""Le tableau de bord doit voir les incidents critiques avant la pagination."""
from datetime import datetime, timedelta, timezone

from app.database.models import Application, Environment, Incident
from app.modules.incidents import lifecycle


async def test_open_incidents_priority_and_history(client, operator_headers, db_session):
    env = db_session.query(Environment).filter_by(name="testing").one()
    app = Application(name="priority", compose_project="priority", environment_id=env.id)
    db_session.add(app)
    db_session.flush()
    now = datetime.now(timezone.utc)
    for i in range(9):
        when = now + timedelta(seconds=i)
        db_session.add(Incident(
            application_id=app.id, title=str(i), severity="critical" if i in (0, 2, 8) else "warning",
            status=lifecycle.RESOLVED if i == 8 else lifecycle.DETECTED, detected_at=when, last_alert_at=when,
        ))
    db_session.commit()

    async def page(params):
        response = await client.get("/api/v1/incidents", params=params, headers=operator_headers)
        assert response.status_code == 200
        data = response.json()
        return data["total"], [item["title"] for item in data["items"]]

    assert await page({"open_only": True, "limit": 5}) == (8, ["2", "0", "7", "6", "5"])
    assert await page({"open_only": True, "limit": 5, "offset": 5}) == (8, ["4", "3", "1"])
    assert await page({"limit": 3}) == (9, ["8", "7", "6"])
