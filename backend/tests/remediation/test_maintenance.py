from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.database.models import Alert, AuditLog, MetricSample
from app.integrations.docker import DiscoveredContainer
from app.modules.detection.service import detect_container
from app.modules.incidents import lifecycle as L
from app.modules.incidents.maintenance import archive_replaced
from app.modules.remediation import catalog, service


def alert(lab, incident, target, identity):
    a = Alert(incident_id=incident.id, container_id=target.id, detected_at=incident.detected_at,
              code="CONTAINER_STOPPED", detector="rule", message="test", severity="critical",
              evidence={"docker_id": identity} if identity else {})
    lab.db.add(a)
    lab.db.commit()


def live(target, created=None):
    return DiscoveredContainer(docker_id=target.docker_id, name=target.name, image=target.image,
                               labels={"com.docker.compose.project": "recoverai-lab"},
                               state="running", created_at=created)


@pytest.mark.parametrize("case,obsolete", [
    ("old", True), ("legacy", True), ("missing", False), ("same", False),
    ("mixed", False), ("still_exists", False), ("approval", False),
])
def test_archive_only_confirmed_replacement(make_lab, case, obsolete):
    lab = make_lab()
    i = lab.incident(status=L.AWAITING_APPROVAL if case == "approval" else L.DETECTED)
    identity = None if case in ("legacy", "missing") else lab.api.docker_id if case == "same" else "old"
    alert(lab, i, lab.api, identity)
    created = datetime.now(timezone.utc) if case == "legacy" else None
    current = [live(lab.api, created), live(lab.database)]
    if case == "mixed":
        alert(lab, i, lab.database, lab.database.docker_id)
    if case == "still_exists":
        current.append(DiscoveredContainer(docker_id="old", name="renamed", image="app", state="exited"))
    for _ in range(2):
        archive_replaced(lab.db, current)
        lab.db.commit()
    assert (i.status == L.OBSOLETE) == obsolete
    assert i.resolved_at is None and (i.closed_at is not None) == obsolete
    assert len(lab.db.scalars(select(AuditLog).where(AuditLog.action == "incident.obsolete")).all()) == int(obsolete)
    assert not L.can_transition(L.DETECTED, L.OBSOLETE)


async def test_admin_pause_resume(client, admin_headers, operator_headers, make_lab, docker):
    lab = make_lab()
    i = lab.incident()
    alert(lab, i, lab.api, lab.api.docker_id)
    path = f"/api/v1/infrastructure/containers/{lab.api.id}"
    assert (await client.patch(path, headers=operator_headers, json={"maintenance": True})).status_code == 403
    response = await client.patch(path, headers=admin_headers, json={"maintenance": True})
    assert response.status_code == 200 and response.json()["maintenance"]
    lab.db.expire_all()
    assert i.status == L.MAINTENANCE
    assert not L.can_transition(L.MAINTENANCE, L.INVESTIGATING)
    now = datetime.now(timezone.utc)
    lab.db.add(MetricSample(container_id=lab.api.id, collected_at=now, status="ok", state="exited"))
    lab.db.commit()
    assert not detect_container(lab.db, lab.api)
    reasons = service.check_preconditions(lab.db, i, catalog.ACTIONS_BY_CODE[catalog.RESTART], lab.api, docker)
    assert any("maintenance" in reason for reason in reasons)
    response = await client.patch(path, headers=admin_headers, json={"maintenance": False})
    assert response.status_code == 200 and not response.json()["maintenance"]
    lab.db.expire_all()
    assert i.status == L.DETECTED and i.resolved_at is None
    assert not detect_container(lab.db, lab.api)
    lab.db.add(MetricSample(container_id=lab.api.id, collected_at=now + timedelta(minutes=1),
                            status="ok", state="exited"))
    lab.db.commit()
    assert detect_container(lab.db, lab.api)[0].code == "CONTAINER_STOPPED"


async def test_pending_approval_blocks_pause(client, admin_headers, make_lab, docker, sent):
    lab = make_lab("production")
    i = lab.incident()
    execution = service.request_remediation(lab.db, i, catalog.RESTART, lab.api, docker, sent.append)
    assert execution.approval is not None
    path = f"/api/v1/infrastructure/containers/{lab.api.id}"
    response = await client.patch(path, headers=admin_headers, json={"maintenance": True})
    assert response.status_code == 409
    lab.db.expire_all()
    assert not lab.api.maintenance and i.status == L.AWAITING_APPROVAL


async def test_mixed_incident_stays_visible_until_all_targets_paused(client, admin_headers, make_lab):
    lab = make_lab()
    i = lab.incident(status=L.INVESTIGATING)
    for c in (lab.api, lab.database):
        alert(lab, i, c, c.docker_id)
    for c, enabled, expected in [(lab.api, True, L.INVESTIGATING), (lab.database, True, L.MAINTENANCE),
                                 (lab.database, False, L.INVESTIGATING)]:
        response = await client.patch(f"/api/v1/infrastructure/containers/{c.id}",
                                      headers=admin_headers, json={"maintenance": enabled})
        assert response.status_code == 200
        lab.db.expire_all()
        assert i.status == expected
