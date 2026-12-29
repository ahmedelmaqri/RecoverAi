"""Lot 2.2 — découverte Docker et validation Admin (cahier §4.3, §5.3)."""
from datetime import datetime, timezone
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import Application, ApplicationStatus, Container, Environment
from app.integrations.docker import DiscoveredContainer, DockerUnavailableError, get_docker_gateway
from app.integrations.docker.client import container_from_attrs
from app.main import app

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "alembic" / "versions" / "c3d5f7a91b24_add_container_discovery_fields.py"
)


def make_container(project, service, docker_id, *, state="running", extra_labels=None, name=None):
    labels = {}
    if project is not None:
        labels["com.docker.compose.project"] = project
        labels["com.docker.compose.service"] = service
    labels.update(extra_labels or {})
    return DiscoveredContainer(
        docker_id=docker_id,
        name=name or f"{project or 'solo'}-{service}-1",
        image=f"{service}:latest",
        state=state,
        health="healthy" if state == "running" else None,
        restart_count=0,
        ports=["0.0.0.0:8080->8080/tcp"],
        labels=labels,
    )


class FakeDockerGateway:
    def __init__(self, containers=None, error=None):
        self.containers = list(containers or [])
        self.error = error

    def list_containers(self):
        if self.error:
            raise self.error
        return list(self.containers)


LAB = [
    make_container("recoverai-lab", "lab-api", "a" * 64),
    make_container("recoverai-lab", "lab-db", "b" * 64),
]


@pytest.fixture
def docker(seeded_users):
    gateway = FakeDockerGateway(
        LAB
        + [
            make_container("recoverai", "backend", "c" * 64),  # RecoverAI lui-même
            make_container("shop", "web", "d" * 64, extra_labels={"recoverai.environment": "testing"}),
            make_container("secret", "vault", "e" * 64, extra_labels={"recoverai.ignore": "true"}),
            make_container(None, "standalone", "f" * 64),
        ]
    )
    app.dependency_overrides[get_docker_gateway] = lambda: gateway
    yield gateway
    app.dependency_overrides.pop(get_docker_gateway, None)


async def scan(client, headers):
    response = await client.post("/api/v1/discovery/scan", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def app_by_project(db: Session, project: str) -> Application:
    return db.execute(select(Application).where(Application.compose_project == project)).scalar_one()


# --- Scan -------------------------------------------------------------------

async def test_scan_groups_by_compose_project_and_excludes(client: AsyncClient, admin_headers, docker, db_session):
    summary = await scan(client, admin_headers)
    assert summary == {
        "applications_created": 2,
        "containers_created": 3,
        "containers_updated": 0,
        "containers_removed": 0,
        "skipped_excluded": 2,
        "skipped_standalone": 1,
    }
    projects = set(db_session.execute(select(Application.compose_project)).scalars())
    assert projects == {"recoverai-lab", "shop"}


async def test_new_applications_are_pending_and_unauthorized(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    lab = app_by_project(db_session, "recoverai-lab")
    assert lab.status == ApplicationStatus.PENDING
    assert lab.environment.name == "production"  # le plus restrictif par défaut
    assert app_by_project(db_session, "shop").environment.name == "testing"  # label recoverai.environment
    for container in db_session.execute(select(Container)).scalars():
        assert not container.is_monitored
        assert not container.is_remediation_allowed
        assert not container.is_chaos_target


async def test_scan_stores_container_details(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    container = db_session.execute(select(Container).where(Container.docker_id == "a" * 64)).scalar_one()
    assert container.service_name == "lab-api"
    assert container.state == "running"
    assert container.health == "healthy"
    assert container.ports == ["0.0.0.0:8080->8080/tcp"]
    assert container.labels["com.docker.compose.project"] == "recoverai-lab"
    assert container.last_seen_at is not None


async def test_rescan_is_idempotent(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    summary = await scan(client, admin_headers)
    assert summary["applications_created"] == 0
    assert summary["containers_created"] == 0
    assert summary["containers_updated"] == 3
    assert db_session.execute(select(Container)).scalars().all().__len__() == 3


async def test_vanished_container_marked_removed(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    docker.containers = [c for c in docker.containers if c.docker_id != "b" * 64]
    summary = await scan(client, admin_headers)
    assert summary["containers_removed"] == 1
    db_session.expire_all()
    container = db_session.execute(select(Container).where(Container.docker_id == "b" * 64)).scalar_one()
    assert container.state == "removed"


async def test_recreated_container_keeps_authorizations(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    lab = app_by_project(db_session, "recoverai-lab")
    await client.post(f"/api/v1/discovery/{lab.id}/validate", headers=admin_headers, json={"decision": "approve"})

    # Compose recrée lab-api : nouvel identifiant Docker, même nom.
    docker.containers[0] = make_container("recoverai-lab", "lab-api", "9" * 64)
    summary = await scan(client, admin_headers)
    assert summary["containers_created"] == 0
    db_session.expire_all()
    container = db_session.execute(select(Container).where(Container.name == "recoverai-lab-lab-api-1")).scalar_one()
    assert container.docker_id == "9" * 64
    assert container.is_monitored is True
    boundary = container.instance_since
    assert boundary is not None
    # Un arrêt puis une reprise de la même instance ne réinitialisent rien.
    for state in ("exited", "running"):
        docker.containers[0] = make_container("recoverai-lab", "lab-api", "9" * 64, state=state)
        await scan(client, admin_headers)
        db_session.expire_all()
        assert container.instance_since == boundary


async def test_scan_docker_unavailable_returns_503(client, admin_headers, docker):
    docker.error = DockerUnavailableError("Docker est injoignable")
    response = await client.post("/api/v1/discovery/scan", headers=admin_headers)
    assert response.status_code == 503


async def test_discovery_is_admin_only(client, operator_headers, docker):
    assert (await client.post("/api/v1/discovery/scan", headers=operator_headers)).status_code == 403
    assert (await client.get("/api/v1/discovery/pending", headers=operator_headers)).status_code == 403
    response = await client.post(
        "/api/v1/discovery/1/validate", headers=operator_headers, json={"decision": "approve"}
    )
    assert response.status_code == 403


# --- Validation ---------------------------------------------------------------

async def test_pending_lists_applications_with_containers(client, admin_headers, docker):
    await scan(client, admin_headers)
    response = await client.get("/api/v1/discovery/pending", headers=admin_headers)
    assert response.status_code == 200
    lab = next(a for a in response.json() if a["compose_project"] == "recoverai-lab")
    assert lab["container_count"] == 2
    assert {c["service_name"] for c in lab["containers"]} == {"lab-api", "lab-db"}


async def test_approve_enables_monitoring_but_never_remediation(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    lab = app_by_project(db_session, "recoverai-lab")
    testing_id = db_session.execute(select(Environment.id).where(Environment.name == "testing")).scalar_one()

    response = await client.post(
        f"/api/v1/discovery/{lab.id}/validate",
        headers=admin_headers,
        json={"decision": "approve", "environment_id": testing_id},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "VALIDATED"
    assert body["environment"]["name"] == "testing"
    assert all(c["is_monitored"] for c in body["containers"])
    assert not any(c["is_remediation_allowed"] for c in body["containers"])

    pending = (await client.get("/api/v1/discovery/pending", headers=admin_headers)).json()
    assert lab.id not in [a["id"] for a in pending]


async def test_approve_without_monitoring(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    lab = app_by_project(db_session, "recoverai-lab")
    response = await client.post(
        f"/api/v1/discovery/{lab.id}/validate",
        headers=admin_headers,
        json={"decision": "approve", "enable_monitoring": False},
    )
    assert not any(c["is_monitored"] for c in response.json()["containers"])


async def test_reject(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    shop = app_by_project(db_session, "shop")
    response = await client.post(
        f"/api/v1/discovery/{shop.id}/validate", headers=admin_headers, json={"decision": "reject"}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "REJECTED"


async def test_validate_twice_conflict(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    shop = app_by_project(db_session, "shop")
    url = f"/api/v1/discovery/{shop.id}/validate"
    await client.post(url, headers=admin_headers, json={"decision": "approve"})
    response = await client.post(url, headers=admin_headers, json={"decision": "reject"})
    assert response.status_code == 409


async def test_validate_unknown_application_or_environment(client, admin_headers, docker, db_session):
    response = await client.post("/api/v1/discovery/999/validate", headers=admin_headers, json={"decision": "approve"})
    assert response.status_code == 404
    await scan(client, admin_headers)
    shop = app_by_project(db_session, "shop")
    response = await client.post(
        f"/api/v1/discovery/{shop.id}/validate",
        headers=admin_headers,
        json={"decision": "approve", "environment_id": 999},
    )
    assert response.status_code == 404


# --- Autorisations par conteneur ----------------------------------------------

async def _validated_lab(client, admin_headers, db_session, *, monitoring=True):
    await scan(client, admin_headers)
    lab = app_by_project(db_session, "recoverai-lab")
    await client.post(
        f"/api/v1/discovery/{lab.id}/validate",
        headers=admin_headers,
        json={"decision": "approve", "enable_monitoring": monitoring},
    )
    return db_session.execute(select(Container.id).where(Container.docker_id == "a" * 64)).scalar_one()


async def test_remediation_requires_monitoring(client, admin_headers, docker, db_session):
    container_id = await _validated_lab(client, admin_headers, db_session, monitoring=False)
    url = f"/api/v1/infrastructure/containers/{container_id}"
    response = await client.patch(url, headers=admin_headers, json={"is_remediation_allowed": True})
    assert response.status_code == 409

    response = await client.patch(
        url, headers=admin_headers, json={"is_monitored": True, "is_remediation_allowed": True}
    )
    assert response.status_code == 200
    assert response.json()["is_remediation_allowed"] is True


async def test_disabling_monitoring_revokes_remediation(client, admin_headers, docker, db_session):
    container_id = await _validated_lab(client, admin_headers, db_session)
    url = f"/api/v1/infrastructure/containers/{container_id}"
    await client.patch(url, headers=admin_headers, json={"is_remediation_allowed": True})
    response = await client.patch(url, headers=admin_headers, json={"is_monitored": False})
    assert response.status_code == 200
    assert response.json()["is_monitored"] is False
    assert response.json()["is_remediation_allowed"] is False


async def test_cannot_monitor_unvalidated_application(client, admin_headers, docker, db_session):
    await scan(client, admin_headers)
    container_id = db_session.execute(select(Container.id).where(Container.docker_id == "d" * 64)).scalar_one()
    response = await client.patch(
        f"/api/v1/infrastructure/containers/{container_id}", headers=admin_headers, json={"is_monitored": True}
    )
    assert response.status_code == 409


async def test_chaos_target_only_in_lab_project(client, admin_headers, docker, db_session):
    lab_container_id = await _validated_lab(client, admin_headers, db_session)
    response = await client.patch(
        f"/api/v1/infrastructure/containers/{lab_container_id}",
        headers=admin_headers,
        json={"is_chaos_target": True},
    )
    assert response.status_code == 200
    assert response.json()["is_chaos_target"] is True

    shop = app_by_project(db_session, "shop")
    await client.post(f"/api/v1/discovery/{shop.id}/validate", headers=admin_headers, json={"decision": "approve"})
    shop_container_id = db_session.execute(select(Container.id).where(Container.docker_id == "d" * 64)).scalar_one()
    response = await client.patch(
        f"/api/v1/infrastructure/containers/{shop_container_id}",
        headers=admin_headers,
        json={"is_chaos_target": True},
    )
    assert response.status_code == 409


async def test_operator_can_read_but_not_authorize(client, admin_headers, operator_headers, docker, db_session):
    container_id = await _validated_lab(client, admin_headers, db_session)
    apps = await client.get("/api/v1/infrastructure/applications?status=VALIDATED", headers=operator_headers)
    assert apps.status_code == 200
    assert [a["compose_project"] for a in apps.json()["items"]] == ["recoverai-lab"]

    containers = await client.get("/api/v1/infrastructure/containers", headers=operator_headers)
    assert containers.json()["total"] == 3

    response = await client.patch(
        f"/api/v1/infrastructure/containers/{container_id}",
        headers=operator_headers,
        json={"is_monitored": False},
    )
    assert response.status_code == 403


async def test_application_and_container_not_found(client, operator_headers, admin_headers, docker):
    assert (await client.get("/api/v1/infrastructure/applications/999", headers=operator_headers)).status_code == 404
    response = await client.patch(
        "/api/v1/infrastructure/containers/999", headers=admin_headers, json={"is_monitored": True}
    )
    assert response.status_code == 404


# --- Couche Docker et base de données -----------------------------------------

def test_container_from_docker_inspect():
    attrs = {
        "Id": "abc",
        "Created": "2026-12-28T23:10:10.826171002Z",
        "Name": "/recoverai-lab-lab-api-1",
        "RestartCount": 2,
        "State": {"Status": "running", "Health": {"Status": "unhealthy"}},
        "Config": {"Image": "lab-api:dev", "Labels": {"com.docker.compose.project": "recoverai-lab"}},
        "NetworkSettings": {"Ports": {"8000/tcp": [{"HostIp": "0.0.0.0", "HostPort": "18000"}], "9000/tcp": None}},
    }
    container = container_from_attrs(attrs)
    assert container.created_at == datetime(2026, 12, 28, 23, 10, 10, 826171, tzinfo=timezone.utc)
    assert container.name == "recoverai-lab-lab-api-1"
    assert container.image == "lab-api:dev"
    assert container.health == "unhealthy"
    assert container.restart_count == 2
    assert container.ports == ["0.0.0.0:18000->8000/tcp", "9000/tcp"]
    assert container.compose_project == "recoverai-lab"


def test_remediation_without_monitoring_rejected_by_database(db_session: Session, seeded_users):
    env_id = db_session.execute(select(Environment.id).where(Environment.name == "testing")).scalar_one()
    application = Application(name="x", compose_project="x", environment_id=env_id)
    db_session.add(application)
    db_session.commit()
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO containers (docker_id, name, application_id, image, is_monitored, "
                "is_remediation_allowed, ports, labels) VALUES ('z', 'z', :app, 'img', false, true, '[]', '{}')"
            ),
            {"app": application.id},
        )
        db_session.flush()
    db_session.rollback()


def test_container_constraint_matches_migration():
    constraint = next(
        c for c in Container.__table__.constraints
        if c.name == "chk_container_remediation_requires_monitoring"
    )
    assert str(constraint.sqltext) in MIGRATION.read_text(encoding="utf-8")
